package com.example.sms.directory.dto;

import java.util.List;

/** Batch import; dryRun defaults to false, as for single-account creation. */
public record ImportStudentsRequest(String classId, List<StudentRow> students, Boolean dryRun) {
    public record StudentRow(String sno, String name) { }
}
