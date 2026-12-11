package com.example.sms.audit;

import java.util.List;

public record GradeAuditPage(List<GradeAuditItem> items, long total, int page, int pageSize) {}
