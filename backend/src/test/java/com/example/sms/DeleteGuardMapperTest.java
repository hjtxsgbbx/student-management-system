package com.example.sms;

import com.example.sms.mapper.CourseMapper;
import com.example.sms.mapper.SchoolClassMapper;
import com.example.sms.mapper.StudentMapper;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 删除闸门的 <b>SQL 级</b>验证。
 *
 * <p>直接调 Mapper，绕开 Service 的预检——目的就是证明「条件写在 SQL 的 WHERE 里」这件事本身有效。
 * 因为预检（先 count 再 delete）中间有窗口，而本库**没有外键**，
 * 一旦窗口期有人加了成员，数据库不会拦，只会留下孤儿行。
 *
 * <p>所以真正的保障是：`DELETE ... WHERE NOT EXISTS (...)`，影响行数为 0 就说明删不得。
 */
class DeleteGuardMapperTest extends ApiTestSupport {

    @Autowired
    private CourseMapper courseMapper;

    @Autowired
    private SchoolClassMapper classMapper;

    @Autowired
    private StudentMapper studentMapper;

    @Test
    @DisplayName("课程还有成员：条件删除影响 0 行，课程仍在")
    void courseWithMembersNotDeleted() {
        assertThat(courseMapper.deleteIfEmpty("crs_01")).isZero();
        assertThat(courseMapper.findById("crs_01")).isNotNull();
    }

    @Test
    @DisplayName("没有成员的课程：条件删除成功")
    void emptyCourseDeleted() {
        // crs_04「Python 程序设计」在种子里没有任何成员
        assertThat(courseMapper.deleteIfEmpty("crs_04")).isEqualTo(1);
        assertThat(courseMapper.findById("crs_04")).isNull();
    }

    @Test
    @DisplayName("班级还有学生：条件删除影响 0 行，班级仍在")
    void classWithStudentsNotDeleted() {
        assertThat(classMapper.deleteIfUnused("cls_01")).isZero();
        assertThat(classMapper.findById("cls_01")).isNotNull();
    }

    @Test
    @DisplayName("学生已加入课程：条件删除影响 0 行，学生仍在")
    void studentInCourseNotDeleted() {
        assertThat(studentMapper.deleteIfUnreferenced("stu_0101")).isZero();
        assertThat(studentMapper.findById("stu_0101")).isNotNull();
    }

    @Test
    @DisplayName("既没进课程也没有成绩的学生：条件删除成功")
    void unreferencedStudentDeleted() {
        assertThat(studentMapper.deleteIfUnreferenced("stu_0408")).isEqualTo(1);
        assertThat(studentMapper.findById("stu_0408")).isNull();
    }

    @Test
    @DisplayName("不存在的 ID：条件删除影响 0 行，不抛异常")
    void nonExistentIdIsNoop() {
        assertThat(courseMapper.deleteIfEmpty("crs_99")).isZero();
        assertThat(classMapper.deleteIfUnused("cls_99")).isZero();
        assertThat(studentMapper.deleteIfUnreferenced("stu_9999")).isZero();
    }
}
