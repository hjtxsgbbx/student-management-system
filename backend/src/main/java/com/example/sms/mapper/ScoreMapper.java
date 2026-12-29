package com.example.sms.mapper;

import com.example.sms.domain.ScoreRow;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 分数。score 为 NULL 表示「未录入」，与 0 分是两种不同的事实（BR08）。
 *
 * <p>用 update + insert 两步而不是 ON DUPLICATE KEY，是为了 MySQL 与 H2 都能跑。
 */
@Mapper
public interface ScoreMapper {

    List<ScoreRow> findByGroup(@Param("groupId") String groupId,
                               @Param("q") String q,
                               @Param("filter") String filter,
                               @Param("limit") int limit,
                               @Param("offset") int offset,
                               @Param("coreTeaching") boolean coreTeaching);

    record Progress(int total, int recorded, int firstMissing) {}

    Progress progress(@Param("groupId") String groupId, @Param("q") String q, @Param("filter") String filter,
                      @Param("coreTeaching") boolean coreTeaching);

    /**
     * 某分组**全部**成员的成绩（不分页）。
     * 暂存的前置读取与确认的全量校验都需要它——用「limit 100000」冒充"全部"是隐患。
     */
    List<ScoreRow> findAllByGroup(@Param("groupId") String groupId);

    int updateScore(@Param("scoresheetId") String scoresheetId,
                    @Param("studentId") String studentId,
                    @Param("score") BigDecimal score,
                    @Param("updatedAt") LocalDateTime updatedAt);

    int insertScore(@Param("scoresheetId") String scoresheetId,
                    @Param("studentId") String studentId,
                    @Param("score") BigDecimal score,
                    @Param("updatedAt") LocalDateTime updatedAt);
}
