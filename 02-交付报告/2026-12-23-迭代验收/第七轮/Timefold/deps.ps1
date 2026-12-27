$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$mvn = (Get-Command mvn.cmd -ErrorAction SilentlyContinue).Source
if (!$mvn) { $mvn = (Get-ChildItem "$HOME/.m2/wrapper/dists/apache-maven-3.9.16" -Filter mvn.cmd -Recurse | Select-Object -First 1).FullName }
& $mvn -B "-Dmaven.repo.local=$PSScriptRoot/repo" "-Dmaven.repo.local.tail=$HOME/.m2/repository" "-DoutputDirectory=$PSScriptRoot/lib" org.apache.maven.plugins:maven-dependency-plugin:3.10.0:copy-dependencies
exit $LASTEXITCODE
