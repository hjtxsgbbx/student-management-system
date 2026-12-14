# CI supplies the repository populated by the verified Maven build.
# A plain local docker build starts with an empty cache and can download dependencies.
FROM scratch AS maven-seed

FROM maven:3.9-eclipse-temurin-17 AS build
WORKDIR /workspace

# Copy production inputs, including db/migration. CI runs the full tests separately.
# maven.test.skip skips test compilation too because src/test is outside this context.
COPY pom.xml ./pom.xml
COPY src/main ./src/main
RUN --mount=type=cache,id=folio-maven-repository,from=maven-seed,target=/root/.m2/repository,sharing=locked \
    --mount=type=secret,id=maven-settings,target=/root/.m2/settings.xml \
    mvn -B -ntp -Dmaven.test.skip=true -Dsms.build.directory=/workspace/target package

FROM eclipse-temurin:17-jre-jammy

RUN groupadd --system --gid 10001 sms \
    && useradd --system --uid 10001 --gid 10001 --home-dir /app --shell /usr/sbin/nologin sms
WORKDIR /app

COPY --from=build /workspace/target/student-management-system-1.0.0.jar /app/app.jar

ENV SPRING_PROFILES_ACTIVE=prod

USER 10001:10001
EXPOSE 8080
STOPSIGNAL SIGTERM

# No container HEALTHCHECK is declared: the runtime image intentionally has no
# curl/wget shell probe. Use /actuator/health/liveness and /readiness externally.
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "-Djava.security.egd=file:/dev/./urandom", "-jar", "/app/app.jar"]
