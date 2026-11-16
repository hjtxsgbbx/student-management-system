package com.example.sms.auth.dto;

import java.util.List;

/**
 * 导航项。<b>由服务端下发</b>，页面不自行判断「我是不是教师」（BR01／BR02）。
 *
 * @param key            导航键，用于高亮当前项
 * @param label          显示文字
 * @param to             目标路由
 * @param carriesStories 该项承载的故事编号
 */
public record NavigationItem(String key, String label, String to, List<String> carriesStories) {
}
