package com.example.sms.auth.dto;

/** Deliberately not logged; values never enter validation error details. */
public record ChangePasswordRequest(String currentPassword, String newPassword) { }
