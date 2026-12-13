import com.example.sms.auth.Passwords;
import java.sql.*;
import java.util.*;
import java.util.regex.Pattern;
import org.flywaydb.core.Flyway;

/** Offline operator tool. No application startup, fallback authentication or stored credentials. */
class DatabaseAdmin {
    private static final Set<String> LEGACY_TABLES = Set.of("teacher", "school_class", "student", "course",
            "course_group", "scoresheet", "course_member", "score", "grade_feedback", "id_seq");
    private static final Pattern ARGON2 = Pattern.compile(
            "^\\$argon2id\\$v=19\\$m=([1-9][0-9]{0,9}),t=([1-9][0-9]{0,9}),p=([1-9][0-9]{0,9})"
                    + "\\$([A-Za-z0-9+/]+)\\$([A-Za-z0-9+/]+)$");

    private static boolean supportedArgon2(String value) {
        if (value.length() > 255) return false;
        var phc = ARGON2.matcher(value);
        if (!phc.matches()) return false;
        try {
            // RFC 9106: m >= 8*p, 1 <= p <= 2^24-1. The Java encoder uses signed
            // ints for m/t; reject overflow rather than accepting an unusable PHC.
            int memory = Integer.parseInt(phc.group(1));
            int iterations = Integer.parseInt(phc.group(2));
            int lanes = Integer.parseInt(phc.group(3));
            if (lanes < 1 || lanes > 0x00ffffff || iterations < 1 || memory < 8L * lanes) return false;
            // Supported imported credentials: salt 8..64 bytes, tag 16..64 bytes.
            // Parsing only: never invoke the Argon2 encoder or verify a password.
            return canonicalBase64(phc.group(4), 8, 64) && canonicalBase64(phc.group(5), 16, 64);
        } catch (IllegalArgumentException invalid) {
            return false;
        }
    }

    private static boolean canonicalBase64(String value, int minimum, int maximum) {
        byte[] decoded = Base64.getDecoder().decode(value);
        return decoded.length >= minimum && decoded.length <= maximum
                && Base64.getEncoder().withoutPadding().encodeToString(decoded).equals(value);
    }

    public static void main(String[] args) {
        try {
            run(args);
        } catch (Exception failure) {
            // SQL exception messages and causes can include JDBC URLs, SQL values or credentials.
            System.err.println("Offline database operation failed; no credential values are logged. Type="
                    + failure.getClass().getSimpleName());
            System.exit(1);
        }
    }

    private static void run(String[] args) throws Exception {
        if (args.length == 0) throw new IllegalArgumentException();
        String command = args[0], confirmation = null;
        Map<String, String> fields = new HashMap<>();
        boolean execute = false;
        for (int i = 1; i < args.length; i++) {
            if ("--execute".equals(args[i])) execute = true;
            else if ("--confirm-database".equals(args[i]) && i + 1 < args.length) confirmation = args[++i];
            else if (Set.of("--login-name", "--teacher-name", "--department").contains(args[i]) && i + 1 < args.length) {
                fields.put(args[i], args[++i]);
            } else throw new IllegalArgumentException();
        }
        String url = required("SPRING_DATASOURCE_URL"), user = required("SPRING_DATASOURCE_USERNAME"),
                password = required("SPRING_DATASOURCE_PASSWORD");
        if (!url.startsWith("jdbc:mysql://") || Pattern.compile("(?i)[?&](user|password)=").matcher(url).find()
                || url.substring("jdbc:mysql://".length()).split("/", 2)[0].contains("@")) {
            throw new IllegalArgumentException("Use a MySQL URL without embedded credentials");
        }
        boolean writes = execute || Set.of("baseline", "migrate", "init-teacher", "init-admin").contains(command);
        try (Connection db = DriverManager.getConnection(url, user, password)) {
            if (writes && !Objects.equals(db.getCatalog(), confirmation)) {
                throw new IllegalArgumentException("Database confirmation does not match");
            }
            if ("init-teacher".equals(command) || "init-admin".equals(command)) {
                initializeAccount(db, fields, "init-admin".equals(command));
                return;
            }
            if ("passwords".equals(command)) {
                migratePasswords(db, execute);
                return;
            }
            if (!Set.of("info", "baseline", "migrate").contains(command) || execute) throw new IllegalArgumentException();
            if ("baseline".equals(command)) checkLegacyBaseline(db);
            Flyway flyway = Flyway.configure().dataSource(url, user, password)
                    .locations("classpath:db/migration").baselineVersion("1").baselineOnMigrate(false)
                    .validateMigrationNaming(true).validateOnMigrate(true).outOfOrder(false).cleanDisabled(true).load();
            switch (command) {
                case "baseline" -> { flyway.baseline(); System.out.println("Explicit baseline 1 recorded."); }
                case "migrate" -> {
                    flyway.migrate();
                    flyway.validate();
                    System.out.println("Migrations applied and validated.");
                }
                default -> {
                    for (var migration : flyway.info().all()) {
                        System.out.println("version=" + migration.getVersion() + " state=" + migration.getState());
                    }
                }
            }
        }
    }

    private static void checkLegacyBaseline(Connection db) throws SQLException {
        Set<String> actual = new HashSet<>();
        try (ResultSet tables = db.getMetaData().getTables(db.getCatalog(), null, "%", new String[]{"TABLE"})) {
            while (tables.next()) actual.add(tables.getString("TABLE_NAME"));
        }
        if (!actual.equals(LEGACY_TABLES)) throw new IllegalStateException("Expected original ten tables and no history");
        for (String table : List.of("teacher", "student")) {
            try (ResultSet column = db.getMetaData().getColumns(db.getCatalog(), null, table, "password")) {
                if (!column.next() || column.getInt("COLUMN_SIZE") != 128) {
                    throw new IllegalStateException("Legacy password column width must be 128");
                }
            }
        }
        // This guard does not replace the operator's complete V1 column/key/index/data comparison.
    }

    private static void migratePasswords(Connection db, boolean execute) throws Exception {
        for (String table : List.of("teacher", "student")) {
            try (ResultSet column = db.getMetaData().getColumns(db.getCatalog(), null, table, "password")) {
                if (!column.next() || column.getInt("COLUMN_SIZE") != 255) {
                    throw new IllegalStateException("Apply V2 before converting passwords");
                }
            }
        }
        Passwords passwords = null; // Instantiate only when actually converting plaintext, never for PHC inspection.
        int scanned = 0, convertible = 0, hashed = 0, inactive = 0, invalid = 0, revoked = 0;
        db.setReadOnly(!execute);
        db.setAutoCommit(false);
        boolean committed = false;
        try {
            for (String table : List.of("teacher", "student")) {
                String idColumn = "teacher".equals(table) ? "teacher_id" : "student_id";
                String role = "teacher".equals(table) ? "TEACHER" : "STUDENT";
                String sql = "SELECT " + idColumn + ",login_name,password FROM " + table
                        + " ORDER BY " + idColumn + (execute ? " FOR UPDATE" : "");
                try (Statement query = db.createStatement();
                     PreparedStatement update = db.prepareStatement("UPDATE " + table + " SET password=? WHERE " + idColumn + "=?");
                     PreparedStatement revoke = db.prepareStatement("DELETE FROM auth_session WHERE user_id=? AND role=?")) {
                    query.setQueryTimeout(30);
                    try (ResultSet rows = query.executeQuery(sql)) {
                        while (rows.next()) {
                            scanned++;
                            String id = rows.getString(1), login = rows.getString(2), value = rows.getString(3);
                            if (value == null) {
                                if ("student".equals(table) && login == null) inactive++;
                                else invalid++;
                            } else if (supportedArgon2(value)) {
                                hashed++;
                            } else if (value.isEmpty() || value.startsWith("$") || value.startsWith("{")) {
                                // Unknown/malformed hash formats must be reset or reviewed, never hashed a second time.
                                invalid++;
                            } else {
                                convertible++;
                                if (execute) {
                                    if (passwords == null) passwords = new Passwords(false);
                                    update.setString(1, passwords.encode(value)); // Preserve spaces and Unicode verbatim.
                                    update.setString(2, id);
                                    if (update.executeUpdate() != 1) throw new SQLException("Concurrent account change");
                                    revoke.setString(1, id);
                                    revoke.setString(2, role);
                                    revoked += revoke.executeUpdate();
                                }
                            }
                        }
                    }
                }
            }
            if (invalid > 0) {
                throw new IllegalStateException("Unsupported credential records require operator review");
            }
            if (execute) { db.commit(); committed = true; }
        } finally {
            if (!committed) db.rollback();
            System.out.printf(Locale.ROOT,
                    "mode=%s scanned=%d convertible=%d alreadyHashed=%d inactive=%d invalid=%d committed=%d sessionsRevoked=%d%n",
                    execute ? "execute" : "dry-run", scanned, convertible, hashed, inactive, invalid,
                    committed ? convertible : 0, committed ? revoked : 0);
        }
    }

    private static void initializeAccount(Connection db, Map<String, String> fields, boolean admin) throws Exception {
        String login = fields.get("--login-name"), name = fields.get("--teacher-name"),
                department = fields.getOrDefault("--department", ""), secret = required(admin ? "FOLIO_INITIAL_ADMIN_PASSWORD" : "FOLIO_INITIAL_TEACHER_PASSWORD");
        if (login == null || !login.matches("[A-Za-z0-9_.-]{3,64}") || name == null || name.isBlank()
                || name.length() > 64 || department.length() > 64) throw new IllegalArgumentException();
        Passwords passwords = new Passwords(false);
        passwords.validate(secret);
        String lockName;
        try (Statement sql = db.createStatement(); ResultSet row = sql.executeQuery(
                "SELECT CONCAT('folio-first-teacher-',LEFT(SHA2(DATABASE(),256),40))")) {
            row.next(); lockName = row.getString(1);
        }
        try (PreparedStatement lock = db.prepareStatement("SELECT GET_LOCK(?,10)")) {
            lock.setString(1, lockName);
            try (ResultSet row = lock.executeQuery()) {
                if (!row.next() || row.getInt(1) != 1) throw new IllegalStateException("Bootstrap lock unavailable");
            }
        }
        db.setAutoCommit(false);
        boolean committed = false;
        try {
            try (Statement sql = db.createStatement()) {
                try (ResultSet row = sql.executeQuery("SELECT COUNT(*) FROM flyway_schema_history WHERE version='3' AND success=1")) {
                    if (!row.next() || row.getInt(1) != 1) throw new IllegalStateException("Migrate V3 first");
                }
                try (ResultSet row = sql.executeQuery(admin ? "SELECT COUNT(*) FROM campus_admin" : "SELECT COUNT(*) FROM teacher")) {
                    if (!row.next() || row.getInt(1) != 0) throw new IllegalStateException(admin ? "An administrator already exists" : "A teacher already exists");
                }
            }
            try (PreparedStatement taken = db.prepareStatement(
                    "SELECT (SELECT COUNT(*) FROM student WHERE login_name=?) + " +
                    "(SELECT COUNT(*) FROM teacher WHERE login_name=?) + (SELECT COUNT(*) FROM campus_admin WHERE login_name=?)")) {
                for (int i=1; i<=3; i++) taken.setString(i, login);
                try (ResultSet row=taken.executeQuery()) {
                    if (!row.next() || row.getInt(1)!=0) throw new IllegalStateException("Login name in use");
                }
            }
            try (PreparedStatement insert = db.prepareStatement(admin ?
                    "INSERT INTO campus_admin (admin_id,login_name,name,password) VALUES (?,?,?,?)" :
                    "INSERT INTO teacher (teacher_id,login_name,name,password,department,created_at) VALUES (?,?,?,?,?,CURRENT_TIMESTAMP)")) {
                insert.setString(1, UUID.randomUUID().toString().replace("-", ""));
                insert.setString(2, login); insert.setString(3, name); insert.setString(4, passwords.encode(secret));
                if (!admin) insert.setString(5, department);
                if (insert.executeUpdate() != 1) throw new SQLException();
            }
            db.commit(); committed = true;
            System.out.println("First " + (admin ? "administrator" : "teacher") + " created. created=1 credential=Argon2id");
        } finally {
            if (!committed) db.rollback();
            try (PreparedStatement unlock = db.prepareStatement("SELECT RELEASE_LOCK(?)")) {
                unlock.setString(1, lockName); unlock.execute();
            }
        }
    }

    private static String required(String name) {
        String value = System.getenv(name);
        if (value == null || value.isEmpty()) throw new IllegalArgumentException(name + " is required");
        return value;
    }
}
