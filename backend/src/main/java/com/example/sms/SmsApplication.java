package com.example.sms;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/**
 * 学生管理系统 · 后端入口。
 *
 * <p>本工程的接口契约、字段口径、业务规则全部来自
 * {@code 系统页面设计详情/} 下的设计稿（22 个端点、BR01—BR15）。
 * 设计与代码的对应关系见 {@code backend/README.md}。
 */
@org.springframework.scheduling.annotation.EnableScheduling
@SpringBootApplication
@MapperScan("com.example.sms.mapper")
public class SmsApplication {

    public static void main(String[] args) {
        SpringApplication.run(SmsApplication.class, args);
    }
}
