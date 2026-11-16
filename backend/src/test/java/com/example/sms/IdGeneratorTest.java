package com.example.sms;

import com.example.sms.common.IdGenerator;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 发号器的契约测试。
 *
 * <p>背景：原来用「读最大值 + 1」发号，并发创建会算出同一个号 → 撞主键 → 500，
 * 而且重试也不收敛（别人的行还没提交，重读的 max 还是旧值）。
 * 现在号码来自 {@code id_seq} 表的原子自增，这里把「从种子值开始、逐个递增」这条契约钉住。
 */
class IdGeneratorTest extends ApiTestSupport {

    @Autowired
    private IdGenerator idGenerator;

    @Test
    @DisplayName("课程 ID 从种子值 crs_05 之后开始，逐个递增")
    void courseIdsAreSequential() {
        assertThat(idGenerator.next("course", "crs_", 2)).isEqualTo("crs_06");
        assertThat(idGenerator.next("course", "crs_", 2)).isEqualTo("crs_07");
        assertThat(idGenerator.next("course", "crs_", 2)).isEqualTo("crs_08");
    }

    @Test
    @DisplayName("四类序号互不干扰")
    void sequencesAreIndependent() {
        String course = idGenerator.next("course", "crs_", 2);
        String clazz = idGenerator.next("class", "cls_", 2);
        String group = idGenerator.next("group", "grp_", 2);
        String sheet = idGenerator.next("scoresheet", "sh_", 2);

        assertThat(course).isEqualTo("crs_06");
        assertThat(clazz).isEqualTo("cls_05");
        assertThat(group).isEqualTo("grp_06");
        assertThat(sheet).isEqualTo("sh_06");
    }

    @Test
    @DisplayName("同一序号连取 20 次，全部不重复")
    void idsNeverRepeat() {
        java.util.Set<String> seen = new java.util.HashSet<>();
        for (int i = 0; i < 20; i++) {
            seen.add(idGenerator.next("course", "crs_", 2));
        }
        assertThat(seen).hasSize(20);
    }
}
