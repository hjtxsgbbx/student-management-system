package com.example.sms.mapper;

import com.example.sms.domain.Course;
import com.example.sms.domain.CourseListRow;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 课程。 */
@Mapper
public interface CourseMapper {

    /** 本人创建的课程 + 三项统计（只列本人的，BR02）。 */
    List<CourseListRow> findByOwner(@Param("teacherId") String teacherId, @Param("q") String q,
                                    @Param("coreTeaching") boolean coreTeaching);

    Course findById(@Param("courseId") String courseId);

    Course findByCode(@Param("code") String code);

    int insert(Course row);

    /**
     * 条件删除：只有「没有任何成员」时才真的删。
     *
     * <p>不能用「先 count 再 delete」——那中间有窗口，别人刚加入成员就会被连人一起删掉，
     * 而本库**没有外键**，数据库不会拦，只会留下孤儿 course_member 行。
     * 返回 0 表示没删（要么不存在，要么还有成员）。
     */
    int deleteIfEmpty(@Param("courseId") String courseId);

    /**
     * 给课程行加排他锁（{@code SELECT ... FOR UPDATE}），用于串行化"按班建分组"。
     *
     * <p>为什么需要：两个请求同时给同一门课加同一个班，都会发现"分组不存在"并尝试插入，
     * 其中一个撞唯一键 {@code uk_group_course_class}。撞完之后**在同一个事务里重查是读不到的**
     * ——MySQL 默认隔离级别是 REPEATABLE READ，快照里看不到别人刚提交的行，
     * 于是"换号重试"永远失败（H2 默认 READ COMMITTED，所以这个问题在 H2 上暴露不出来）。
     * 先锁住课程行，后来的请求就会等前一个提交完，再查就能查到分组。
     */
    String lockById(@Param("courseId") String courseId);

    /** 成员数（BR06：不为 0 就不能删）。 */
    int countMembers(@Param("courseId") String courseId);

    /** 已有草稿分数的成员数（删除被拒时回给前端看关联关系）。 */
    int countMembersWithDraftScore(@Param("courseId") String courseId);

    /** 该课程的成绩记录数。 */
    int countScores(@Param("courseId") String courseId);

    CourseListRow findStatById(@Param("courseId") String courseId, @Param("coreTeaching") boolean coreTeaching);

    String findMaxCourseId();
}
