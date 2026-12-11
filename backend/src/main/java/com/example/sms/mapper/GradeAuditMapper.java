package com.example.sms.mapper;

import com.example.sms.audit.FeedbackSnapshot;
import com.example.sms.audit.GradeAuditEvent;
import com.example.sms.audit.GradeAuditWrite;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface GradeAuditMapper {
    int insert(GradeAuditWrite event);

    FeedbackSnapshot findFeedbackForUpdate(@Param("teacherId") String teacherId,
                                          @Param("scoresheetId") String scoresheetId,
                                          @Param("studentId") String studentId);

    long countOwned(@Param("teacherId") String teacherId, @Param("courseId") String courseId,
                    @Param("action") String action, @Param("q") String q);

    List<GradeAuditEvent> findOwned(@Param("teacherId") String teacherId,
                                   @Param("courseId") String courseId, @Param("action") String action,
                                   @Param("q") String q, @Param("limit") int limit,
                                   @Param("offset") long offset);
}
