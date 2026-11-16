package com.example.sms.mapper;

import com.example.sms.domain.SchoolClass;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 班级（共享目录）。 */
@Mapper
public interface SchoolClassMapper {

    List<SchoolClass> findAll();

    SchoolClass findById(@Param("classId") String classId);

    SchoolClass findByName(@Param("name") String name);

    int insert(SchoolClass row);

    int updateName(@Param("classId") String classId, @Param("name") String name);

    /** 条件删除：无学生且未被任何课程分组引用时才真的删（BR06 的并发安全版）。 */
    int deleteIfUnused(@Param("classId") String classId);

    /** 该班当前学生数。 */
    int countStudents(@Param("classId") String classId);

    /** 该班被多少个历史课程分组引用（BR06：人数为 0 也可能不能删）。 */
    int countGroupRefs(@Param("classId") String classId);

    /** 该班是否有成绩单（有即说明有历史成绩要保留可查）。 */
    int countScoreSheets(@Param("classId") String classId);

    String findMaxClassId();
}
