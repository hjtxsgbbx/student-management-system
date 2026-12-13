package com.example.sms.campus;

import com.example.sms.auth.CurrentUser;
import com.example.sms.common.Role;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
public class CampusAccounts {
    private final JdbcTemplate db;
    public CampusAccounts(JdbcTemplate db) { this.db = db; }

    public record Account(CurrentUser user, String hash) {}

    public Account forLogin(String login) {
        return db.query("SELECT * FROM campus_admin WHERE login_name=? FOR UPDATE",
                (r,n) -> new Account(new CurrentUser(r.getString("admin_id"), login, r.getString("name"),
                        Role.ADMIN, "教务处"), r.getString("password")), login).stream().findFirst().orElse(null);
    }

    public CurrentUser resolve(String id) {
        return db.query("SELECT name,login_name FROM campus_admin WHERE admin_id=?",
                (r,n) -> new CurrentUser(id, r.getString("login_name"),r.getString("name"),
                        Role.ADMIN, "教务处"), id).stream().findFirst().orElse(null);
    }

    public void updatePassword(String id, String hash) {
        db.update("UPDATE campus_admin SET password=? WHERE admin_id=?", hash, id);
    }

    public boolean enabled(String id) {
        return db.queryForObject("SELECT COUNT(*) FROM campus_hold WHERE teacher_id=?", Integer.class, id) == 0;
    }
}
