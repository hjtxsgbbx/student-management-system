package com.example.sms.directory.dto;

import jakarta.validation.constraints.NotNull;

/** 新建／重命名班级。名称全局唯一。 */
public record ClassRequest(@NotNull(message = "班级名称不能为空") String name) {
}
