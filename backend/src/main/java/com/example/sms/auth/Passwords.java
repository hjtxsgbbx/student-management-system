package com.example.sms.auth;

import com.example.sms.common.ValidationEx;
import java.security.SecureRandom;
import java.util.Base64;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.security.crypto.argon2.Argon2PasswordEncoder;
import org.springframework.stereotype.Component;

/** One password policy and adaptive hash for every credential creation path. */
@Component
public class Passwords {
    public static final int MIN_LENGTH = 15;
    public static final int MAX_LENGTH = 128;
    private final Argon2PasswordEncoder encoder = new Argon2PasswordEncoder(16, 32, 1, 19456, 2);
    private final SecureRandom random = new SecureRandom();
    private final String dummyHash = encoder.encode(randomValue());
    private final boolean demoMode;

    public Passwords(@Value("${app.auth.demo-mode:false}") boolean demoMode) {
        this.demoMode = demoMode;
    }

    public String encode(String value) { return encoder.encode(value); }

    public boolean matches(String value, String encoded) {
        boolean supported = encoded != null && encoded.startsWith("$argon2id$") && encoded.length() <= 255;
        try {
            boolean matches = encoder.matches(value == null ? "" : value, supported ? encoded : dummyHash);
            return supported && value != null && matches;
        } catch (IllegalArgumentException ex) {
            encoder.matches("invalid", dummyHash);
            return false;
        }
    }

    public void validate(String value) {
        int length = value == null ? 0 : value.codePointCount(0, value.length());
        if (length < MIN_LENGTH || length > MAX_LENGTH) {
            throw ValidationEx.field("newPassword", null, "新口令需为 15 至 128 个字符，可使用空格和中文");
        }
    }

    public String initialPassword() { return demoMode ? "123456" : randomValue(); }
    public boolean demoMode() { return demoMode; }

    private String randomValue() {
        byte[] bytes = new byte[18];
        random.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }
}
