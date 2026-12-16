package com.example.sms.auth.dto;

/** The operator confirms an in-person check. No identity document data is collected. */
public record AssistedRecoveryRequest(String targetRole, String targetId, String identifier,
                                      boolean identityVerified, String currentPassword) { }
