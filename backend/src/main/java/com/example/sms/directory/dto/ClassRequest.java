package com.example.sms.directory.dto;

import jakarta.validation.constraints.NotBlank;

/** 新建／重命名班级。名称全局唯一。 */
public record ClassRequest(@NotBlank(message = "班级名称不能为空") String name) {
}
