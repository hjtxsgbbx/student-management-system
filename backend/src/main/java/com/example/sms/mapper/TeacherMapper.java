package com.example.sms.mapper;

import com.example.sms.domain.Teacher;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface TeacherMapper {

    Teacher findByLoginName(@Param("loginName") String loginName);

    Teacher findById(@Param("teacherId") String teacherId);

    String findNameById(@Param("teacherId") String teacherId);
}
