package com.example.sms.mapper;

import com.example.sms.domain.CourseMember;
import com.example.sms.domain.MemberRow;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 课程成员。 */
@Mapper
public interface CourseMemberMapper {

    int insert(CourseMember row);

    CourseMember find(@Param("courseId") String courseId,
                      @Param("studentId") String studentId);

    List<MemberRow> findByCourse(@Param("courseId") String courseId);

    List<MemberRow> classRoster(@Param("courseId") String courseId, @Param("classId") String classId);

    MemberRow findRecord(@Param("courseId") String courseId, @Param("studentId") String studentId);

    int deleteBlankScore(@Param("scoresheetId") String scoresheetId, @Param("studentId") String studentId);

    int delete(@Param("courseId") String courseId, @Param("studentId") String studentId);

    int countByCourse(@Param("courseId") String courseId);

    int countByGroup(@Param("groupId") String groupId);
}
