package com.example.sms.mapper;

import com.example.sms.domain.CourseGroup;
import com.example.sms.domain.GroupRow;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 课程内的班级分组（加入时快照，BR05）。 */
@Mapper
public interface CourseGroupMapper {

    List<GroupRow> findByCourse(@Param("courseId") String courseId);

    CourseGroup findById(@Param("groupId") String groupId);

    CourseGroup findByCourseAndClass(@Param("courseId") String courseId,
                                     @Param("classId") String classId);


    int insert(CourseGroup row);

    int deleteById(@Param("groupId") String groupId);

    int countMembers(@Param("groupId") String groupId);

    String findMaxGroupId();
}
