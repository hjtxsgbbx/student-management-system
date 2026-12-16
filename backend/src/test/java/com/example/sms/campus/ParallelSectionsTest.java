package com.example.sms.campus;

import com.example.sms.ApiTestSupport;
import org.junit.jupiter.api.Test;
import org.springframework.test.context.TestPropertySource;
import static org.assertj.core.api.Assertions.assertThat;

@TestPropertySource(properties={"sms.allow-parallel-sections=true",
        "spring.datasource.url=jdbc:h2:mem:parallel;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1"})
class ParallelSectionsTest extends ApiTestSupport {
    @Test void sameTeacherUsesTwoSectionCodesWithSeparateRostersScoresAndQueues() throws Exception {
        String admin=login("admin01"), student=studentToken(), second=login("s2026010102");
        jdbc.update("INSERT INTO campus_term VALUES ('multi','平行班学期','2001-01-01','2199-01-01')");
        String data="""
                {"teacherId":"t_01","code":"SAME-1","name":"数学","termId":"multi","capacity":1,"credits":3}
                """;
        String path="/api/campus/offerings";
        String a=ok(postReq(path,admin,data)).get("courseId").asText();
        String b=ok(postReq(path,admin,data)).get("courseId").asText();
        expect(409,postReq(path,admin,data.replace("数学","代数")));
        var rows=ok(getReq("/api/teacher/courses?q=SAME-1",teacherToken())).get("items");
        assertThat(rows).hasSize(2);
        assertThat(rows.get(0).get("sectionCode").asText()).isNotEqualTo(rows.get(1).get("sectionCode").asText());
        String enrollment="/api/schedule/enroll/";
        ok(postReq(enrollment+a,student,"{}"));
        expect(409,postReq(enrollment+b,student,"{}"));
        ok(postReq(enrollment+b,second,"{}"));
        ok(postReq(enrollment+a,login("s2026010103"),"{}"));
        assertThat(jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id=?",String.class,b)).containsExactly("stu_0102");
        assertThat(jdbc.queryForList("SELECT course_id FROM campus_waitlist WHERE course_id IN (?,?)",String.class,a,b)).containsExactly(a);
        assertThat(jdbc.queryForObject("SELECT COUNT(DISTINCT scoresheet_id) FROM scoresheet WHERE course_id IN (?,?)",Integer.class,a,b)).isEqualTo(2);
        jdbc.update("INSERT INTO campus_room VALUES ('test-multi','分班教室',40)");
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                VALUES ('a-only',?,'test-multi','CLASS','2030-05-04','10:00','11:00')
                """,a);
        assertThat(ok(getReq("/api/schedule",student)).toString()).contains("a-only");
        assertThat(ok(getReq("/api/schedule",second)).toString()).doesNotContain("a-only");
        String teacher=teacherToken();
        var board=ok(getReq("/api/teacher/gradebook",teacher)).get("groups");
        var weights=ok(getReq("/api/results/weights",teacher));
        for (String id : new String[]{a,b}) {
            String section=jdbc.queryForObject("SELECT code FROM course WHERE course_id=?",String.class,id);
            for (var list : java.util.List.of(board,weights)) {
                assertThat(list).anySatisfy(item -> {
                    assertThat(item.path("courseId").asText()).isEqualTo(id);
                    assertThat(item.path("sectionCode").asText()).isEqualTo(section);
                });
            }
        }
        publish(teacher,a,"stu_0101",81);
        publish(teacher,b,"stu_0102",94);
        verifyStudent(student,a,b,81);
        verifyStudent(second,b,a,94);
    }

    private void publish(String teacher, String course, String student, int score) throws Exception {
        String group=jdbc.queryForObject("SELECT group_id FROM course_member WHERE course_id=?",String.class,course);
        String sheet="/api/teacher/courses/"+course+"/scoresheets/"+group;
        int version=ok(getReq(sheet,teacher)).get("version").asInt();
        var updated=ok(putReq(sheet,teacher,"""
                {"version":%d,"scores":[{"studentId":"%s","score":%d}]}
                """.formatted(version,student,score)));
        ok(postReq(sheet+"/confirm?version="+updated.get("version").asInt(),teacher,"{}"));
        expect(409,postReq(sheet+"/confirm?version="+updated.get("version").asInt(),teacher,"{}"));
    }

    private void verifyStudent(String token,String course,String other,int mark) throws Exception {
        int found=0;
        for (var item : ok(getReq("/api/student/courses",token)).get("items")) {
            assertThat(item.path("courseId").asText()).isNotEqualTo(other);
            if (course.equals(item.path("courseId").asText())) {
                assertThat(item.get("score").asInt()).isEqualTo(mark);
                found++;
            }
        }
        assertThat(found).isOne();
        assertThat(jdbc.queryForObject("""
                SELECT COUNT(*) FROM campus_notice WHERE event_key=CONCAT('published-',
                    (SELECT scoresheet_id FROM scoresheet WHERE course_id=?))
                """,Integer.class,course)).isOne();
    }
}
