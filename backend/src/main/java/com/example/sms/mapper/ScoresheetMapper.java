package com.example.sms.mapper;

import com.example.sms.domain.Scoresheet;
import com.example.sms.workspace.GradeRoster;
import java.time.LocalDateTime;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 成绩单。 */
@Mapper
public interface ScoresheetMapper {

    Scoresheet findById(@Param("scoresheetId") String scoresheetId);

    Scoresheet findByGroupId(@Param("groupId") String groupId);

    Scoresheet findByGroupIdForUpdate(@Param("groupId") String groupId);

    GradeRoster inspectRoster(Scoresheet sheet);

    int insert(Scoresheet row);

    /** 成员变更与成绩共用公布版本。新建空组的首批成员仍使用初始版本。 */
    int advanceRosterVersion(@Param("groupId") String groupId);

    /**
     * 乐观锁闸门（BR12）：只有版本号仍是 expectedVersion 时才 +1。
     *
     * <p>返回 1 表示"我抢到了"，可以继续写分数；返回 0 表示别人先改了，本次必须放弃。
     * 必须在写分数**之前**执行，否则两个并发请求都会通过版本校验、都写分数，
     * 变成"后写覆盖先写"的丢更新——那正是 BR12 要防的事。
     */
    int increaseVersionIfMatch(@Param("scoresheetId") String scoresheetId,
                               @Param("expectedVersion") Integer expectedVersion);

    /**
     * 最终确认（BR10）：只有当前是 DRAFT 且版本号仍为 expectedVersion 时才置为 CONFIRMED。
     *
     * <p>条件写在 SQL 里而不是只用 Java 判断：两个请求同时点确认时，
     * 只有第一个能把 DRAFT 改成 CONFIRMED，后一个影响行数为 0，不会把 confirmed_by 覆盖掉。
     */
    int confirmIfDraft(@Param("scoresheetId") String scoresheetId,
                       @Param("expectedVersion") Integer expectedVersion,
                       @Param("confirmedAt") LocalDateTime confirmedAt,
                       @Param("confirmedBy") String confirmedBy);

    String findMaxScoresheetId();

    /** 分组被移空后连带删掉成绩单，不残留空分组（P5-04）。 */
    int deleteByGroupId(@Param("groupId") String groupId);
}
