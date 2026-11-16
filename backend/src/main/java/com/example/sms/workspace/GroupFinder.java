package com.example.sms.workspace;

import com.example.sms.domain.CourseGroup;
import com.example.sms.mapper.CourseGroupMapper;
import com.example.sms.mapper.ScoresheetMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * 在**独立事务**里查分组。
 *
 * <p>为什么需要它：MySQL 默认隔离级别是 REPEATABLE READ，一个事务里普通 SELECT 会固定快照；
 * 即使并发事务已经提交了分组，当前事务**也读不到**（H2 默认 READ COMMITTED，所以这个问题在 H2 上看不出来）。
 *
 * <p>撞唯一键之后，外层事务要么看见的是旧快照、要么看见的仍是未提交数据，
 * 所以这里用 {@code REQUIRES_NEW} 起一个全新事务去读——它的快照从此刻开始，能看到已提交的行。
 */
@Service
public class GroupFinder {

    private final CourseGroupMapper groupMapper;
    private final ScoresheetMapper scoresheetMapper;

    public GroupFinder(CourseGroupMapper groupMapper, ScoresheetMapper scoresheetMapper) {
        this.groupMapper = groupMapper;
        this.scoresheetMapper = scoresheetMapper;
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW, readOnly = true)
    public CourseGroup findCommitted(String courseId, String classId) {
        return groupMapper.findByCourseAndClass(courseId, classId);
    }

    /**
     * 该分组是否已有成绩单（独立事务读，用于 {@code uk_sheet_group} 撞键之后）。
     *
     * <p>同样是因为 REPEATABLE READ 的快照：外层事务里查不到别人刚提交的成绩单，
     * 于是"换个 sheet_id 重试"会一直撞 group_id 这个唯一键。
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW, readOnly = true)
    public boolean scoresheetExists(String groupId) {
        return scoresheetMapper.findByGroupId(groupId) != null;
    }
}
