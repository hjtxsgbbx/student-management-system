package com.example.sms.schedule;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.ValidationEx;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Component;

import static com.example.sms.schedule.EnrollmentGuard.conflict;

@Component
class AcademicRules {
    private final JdbcTemplate db;
    private final NamedParameterJdbcTemplate named;

    AcademicRules(JdbcTemplate db, NamedParameterJdbcTemplate named) {
        this.db = db;
        this.named = named;
    }

    record Policy(String termId, String classId, BigDecimal creditLimit, boolean allowConflict,
                  boolean requireApproval, Integer version) {}
    record Credits(String termId, BigDecimal enrolled, BigDecimal limit, BigDecimal approved, boolean allowConflict) {
        BigDecimal effective() { return limit == null || approved == null ? limit : limit.max(approved); }

        String blockReason(BigDecimal additional) {
            BigDecimal cap = effective();
            if (cap == null || enrolled.add(additional).compareTo(cap) <= 0) return null;
            return "超过学期学分上限 "+cap.stripTrailingZeros().toPlainString()+"，请在教务申请中办理超限审批";
        }
    }

    int save(Policy policy) {
        if (!ScheduleStore.admin(AuthContext.require())) throw AuthContext.forbidden();
        String scope = policy.classId == null ? "" : policy.classId;
        if (policy.version == null || policy.version < 0 || policy.termId == null
                || policy.creditLimit != null && !validAmount(policy.creditLimit)) {
            throw ValidationEx.field("creditLimit", null, "学分上限须大于 0、不超过 999，最多两位小数");
        }
        if (db.queryForObject("SELECT COUNT(*) FROM campus_term WHERE term_id=?",Integer.class,policy.termId)==0)
            throw conflict("TERM_CHANGED","学期不存在");
        if (!scope.isEmpty() && db.queryForList("SELECT class_id FROM school_class WHERE class_id=? FOR UPDATE",scope).isEmpty())
            throw conflict("CLASS_CHANGED","班级已变更");
        int current = db.queryForObject("SELECT COALESCE(MAX(revision),0) FROM academic_policy WHERE term_id=? AND cohort=?",
                Integer.class,policy.termId,scope);
        if (current!=policy.version) throw conflict("POLICY_CHANGED","规则已变更，请刷新");
        // Class-specific rules override credits only. Safety settings always apply to the entire term.
        db.update("""
                INSERT INTO academic_policy(term_id,cohort,credit_limit,allow_conflict,require_approval,revision)
                VALUES (?,?,?,?,?,?) ON DUPLICATE KEY UPDATE credit_limit=?,allow_conflict=?,require_approval=?,revision=revision+1
                """,policy.termId,scope,policy.creditLimit,scope.isEmpty() && policy.allowConflict,
                scope.isEmpty() && policy.requireApproval,1,policy.creditLimit,
                scope.isEmpty() && policy.allowConflict,scope.isEmpty() && policy.requireApproval);
        return current+1;
    }

    static boolean validAmount(BigDecimal n) {
        return n != null && n.signum()>0 && n.compareTo(BigDecimal.valueOf(999))<=0 && n.stripTrailingZeros().scale()<=2;
    }

    List<Credits> credits(String student, String term) {
        return creditsForTerms(student, "".equals(term) ? List.of() : Collections.singletonList(term));
    }

    // Read all terms for the academic desk, or just the terms on one enrollment page.
    List<Credits> creditsForTerms(String student, List<String> terms) {
        String filter = terms.isEmpty() ? "" : " AND t.term_id IN (:terms)";
        return named.query("""
                SELECT t.term_id,
                  COALESCE((SELECT SUM(o.credits) FROM campus_offering o JOIN course_member m ON m.course_id=o.course_id
                    WHERE m.student_id=s.student_id AND o.term_id=t.term_id),0),
                  COALESCE(c.credit_limit,p.credit_limit),
                  (SELECT MAX(r.amount) FROM academic_request r WHERE r.actor_id=s.student_id AND r.actor_role='STUDENT'
                      AND r.term_id=t.term_id AND r.kind='CREDIT' AND r.status='APPROVED'),
                  COALESCE(p.allow_conflict,0)
                FROM campus_term t CROSS JOIN student s
                LEFT JOIN academic_policy p ON p.term_id=t.term_id AND p.cohort=''
                LEFT JOIN academic_policy c ON c.term_id=t.term_id AND c.cohort=s.class_id
                WHERE s.student_id=:student
                """ + filter + " ORDER BY t.starts_on DESC", Map.of("student",student,"terms",terms),
                (rs,i)->new Credits(rs.getString(1),rs.getBigDecimal(2),rs.getBigDecimal(3),rs.getBigDecimal(4),
                        rs.getBoolean(5)));
    }

    Credits current(String student,String term) {
        return credits(student,term).stream().findFirst().orElseThrow(()->conflict("TERM_CHANGED","学期或学生已变更"));
    }

    // Called after the student row lock, including on graduation from a waitlist.
    String check(String course, String student, String clash) {
        return check(course,student,clash,false);
    }

    String check(String course, String student, String clash, boolean equalCreditSwitch) {
        if (clash!=null && !clash.equals(TIME_CONFLICT)) return clash;
        return db.query("""
                SELECT o.term_id,o.credits FROM campus_offering o
                WHERE o.course_id=? AND EXISTS (SELECT 1 FROM academic_policy p WHERE p.term_id=o.term_id)
                """, rs->{
            if (!rs.next()) return clash;
            var balance=current(student,rs.getString(1));
            String block=balance.blockReason(equalCreditSwitch ? BigDecimal.ZERO : rs.getBigDecimal(2));
            if (block!=null) return block;
            if (clash!=null && balance.allowConflict && db.queryForObject("""
                    SELECT COUNT(*) FROM academic_request r JOIN campus_offering o ON o.course_id=r.course_id
                    JOIN campus_term t ON t.term_id=o.term_id
                    WHERE r.kind='CONFLICT' AND r.actor_id=? AND r.course_id=? AND r.status='APPROVED'
                      AND r.session_version=o.revision AND ?<=COALESCE(o.add_closes_on,t.ends_on)
                    """,Integer.class,student,course,LocalDate.now())>0) return null;
            return clash;
        },course);
    }

    static final String TIME_CONFLICT="与已选课程的上课或考试时间冲突";

    static boolean approvalRequired(JdbcTemplate db,String course) {
        return db.queryForObject("""
                SELECT COUNT(*) FROM academic_policy p JOIN campus_offering o ON o.term_id=p.term_id
                WHERE o.course_id=? AND p.cohort='' AND p.require_approval=1
                """,Integer.class,course)>0;
    }
}
