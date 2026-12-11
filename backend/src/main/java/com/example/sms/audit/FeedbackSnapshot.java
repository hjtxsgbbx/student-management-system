package com.example.sms.audit;

/** Read while holding the parent sheet lock, independently of the sheet version. */
public record FeedbackSnapshot(String note, int version) {}
