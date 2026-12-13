package com.example.sms.directory.dto;

/** The source class is required so a stale directory cannot overwrite a later move. */
public record TransferStudentRequest(String classId, String expectedClassId, String reason) { }
