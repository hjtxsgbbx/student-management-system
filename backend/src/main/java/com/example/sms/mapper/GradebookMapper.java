package com.example.sms.mapper;

import com.example.sms.gradebook.GroupSummary;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface GradebookMapper {
    List<GroupSummary> findGroups(@Param("teacherId") String teacherId,
                                  @Param("coreTeaching") boolean coreTeaching);
    int countPublishedMember(@Param("sheetId") String sheetId, @Param("studentId") String studentId);
    int insertNote(@Param("sheetId") String sheetId, @Param("studentId") String studentId, @Param("note") String note);
    int reviseNote(@Param("sheetId") String sheetId, @Param("studentId") String studentId,
                   @Param("note") String note, @Param("version") int version);
}
