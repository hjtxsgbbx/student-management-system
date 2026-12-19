package com.example.sms.mapper;

import com.example.sms.domain.Student;
import com.example.sms.domain.SchoolClass;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 学生档案 + 学生账号。 */
@Mapper
public interface StudentMapper {
    Student findByIdForUpdate(@Param("studentId") String studentId);
    Student findByLoginNameForUpdate(@Param("loginName") String loginName);
    int updatePassword(@Param("studentId") String studentId, @Param("password") String password);


    Student findById(@Param("studentId") String studentId);

    Student findByLoginName(@Param("loginName") String loginName);

    Student findBySno(@Param("sno") String sno);

    /** One-based duplicate input rows, using the actual sno column collation. */
    List<Integer> findDuplicateSnoRows(@Param("snos") List<String> snos);

    /** 学生自助注册：给已有档案补登录名与口令（档案本身不新建）。 */
    int updateAccount(@Param("studentId") String studentId,
                      @Param("loginName") String loginName,
                      @Param("password") String password);

    /** 班级内搜索：学号前缀 或 姓名片段（S03）。 */
    List<Student> searchInClass(@Param("classId") String classId,
                                @Param("q") String q,
                                @Param("limit") int limit,
                                @Param("offset") int offset);

    int countInClass(@Param("classId") String classId, @Param("q") String q);

    /** 该班全部学生（不分页）。批量加入要用全部，不能用「一个很大的 limit」冒充。 */
    List<Student> findByClassForUpdate(@Param("classId") String classId);

    /** Initialize and lock the student counter until the account transaction completes. */
    int ensureStudentIdSequence();

    int insert(Student row);

    /** Lock the target class so deletion cannot race an import or transfer. */
    SchoolClass findClassByIdForUpdate(@Param("classId") String classId);

    /** Change only the live class, with an optimistic source-class guard. */
    int updateClass(@Param("studentId") String studentId, @Param("classId") String classId,
                    @Param("expectedClassId") String expectedClassId);

    /** 条件删除：无课程成员且无已填成绩时才真的删（BR06 的并发安全版）。 */
    int deleteIfUnreferenced(@Param("studentId") String studentId);

    boolean hasAcademicRecord(@Param("studentId") String studentId);

    boolean hasWaitlistTicket(@Param("studentId") String studentId);

    boolean hasStudentHistory(@Param("studentId") String studentId);

    /** Lock before the first account lookup so all roles see newly committed login names. */
    int lockAccountNames();

    /** 账号基础名是否已被占用（E4-6：占用则自动后缀）。 */
    int countByLoginName(@Param("loginName") String loginName);

    /** 该学生加入了几门课程（BR06：已加入课程不可删）。 */
    int countCourseMemberships(@Param("studentId") String studentId);

    /** 该学生有多少条成绩记录（BR06）。 */
    int countScores(@Param("studentId") String studentId);

    List<String> findCourseIdsByStudent(@Param("studentId") String studentId);

    /** 学生侧：本人已加入的全部课程与成绩单状态（含未公布的课程）。 */
    List<com.example.sms.domain.StudentCourseRow> findCoursesOfStudent(
            @Param("studentId") String studentId);

    String findMaxStudentId();
}
