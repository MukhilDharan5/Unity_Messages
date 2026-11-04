#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
if [[ -z "${ANDROID_HOME:-}" && -d ../Unity_Android/.tools/android-sdk ]]; then export ANDROID_HOME="$(realpath ../Unity_Android/.tools/android-sdk)"; fi
if [[ -z "${JAVA_HOME:-}" && -x ../Unity_Android/.tools/jdk21/bin/java ]]; then export JAVA_HOME="$(realpath ../Unity_Android/.tools/jdk21)"; fi
gradle_command=./gradlew
if [[ -x ../Unity_Android/.tools/gradle-9.6.0/bin/gradle ]]; then
    gradle_command="$(realpath ../Unity_Android/.tools/gradle-9.6.0/bin/gradle)"
    if [[ -z "${GRADLE_USER_HOME:-}" ]]; then export GRADLE_USER_HOME="$PWD/.tools/gradle"; fi
    if [[ -z "${GRADLE_RO_DEP_CACHE:-}" && -d ../Unity_Android/.tools/gradle/caches/modules-2 ]]; then export GRADLE_RO_DEP_CACHE="$(realpath ../Unity_Android/.tools/gradle/caches)"; fi
fi
"$gradle_command" :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :ipc:lintDebug --console=plain "$@"
python3 tools/package.py
