package com.example.sms.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 业务 ID 发号器（配合 {@code id_seq} 单行表）。
 *
 * <p>为什么不直接「读最大值 + 1」：并发创建时所有请求读到同一个 max，算出同一个号，
 * 撞主键后即使换个号重试、重读的 max 仍未提交，于是反复算出同一个号——重试也不会收敛。
 *
 * <p>这里靠 {@code UPDATE ... SET next_val = next_val + 1} 的行锁：同一行上只有一个事务能改，
 * 后到的事务会阻塞到前者提交，因此拿到的一定是新的号。
 */
@Mapper
public interface IdSeqMapper {

    /** 原子 +1（行锁在这里生效） */
    int bump(@Param("name") String name);

    /** 读当前值（调用方处于同一事务，读得到自己刚 +1 的结果） */
    Integer current(@Param("name") String name);
}
