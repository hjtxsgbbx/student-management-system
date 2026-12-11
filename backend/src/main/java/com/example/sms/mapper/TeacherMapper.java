package com.example.sms.mapper;

import com.example.sms.domain.Teacher;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface TeacherMapper {
    Teacher findByIdForUpdate(@Param("teacherId") String teacherId);
    Teacher findByLoginNameForUpdate(@Param("loginName") String loginName);
    int updatePassword(@Param("teacherId") String teacherId, @Param("password") String password);


    Teacher findByLoginName(@Param("loginName") String loginName);

    Teacher findById(@Param("teacherId") String teacherId);

    String findNameById(@Param("teacherId") String teacherId);
}
