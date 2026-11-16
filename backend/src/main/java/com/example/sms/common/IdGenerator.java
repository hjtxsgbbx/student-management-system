package com.example.sms.common;

import com.example.sms.mapper.IdSeqMapper;
import org.springframework.stereotype.Component;

/**
 * 业务 ID 发号器。
 *
 * <p>形态保持 `crs_06` / `cls_05` 这种「前缀 + 两位序号」，与种子数据一致、便于人工核对，
 * 但号码来源于 {@code id_seq} 表的原子自增，不再靠「读最大值 + 1」
 * （后者在并发创建时会算出重复号 → 撞主键 → 500）。
 */
@Component
public class IdGenerator {

    private final IdSeqMapper idSeqMapper;

    public IdGenerator(IdSeqMapper idSeqMapper) {
        this.idSeqMapper = idSeqMapper;
    }

    /**
     * 取下一个 ID，如 {@code next("course", "crs_", 2)} → {@code crs_06}。
     *
     * <p>必须在事务内调用：bump 的行锁会保持到事务提交，从而把并发的发号排成队。
     */
    public String next(String seqName, String prefix, int width) {
        idSeqMapper.bump(seqName);
        Integer value = idSeqMapper.current(seqName);
        return Ids.ofSequence(prefix, value == null ? 1 : value, width);
    }
}
