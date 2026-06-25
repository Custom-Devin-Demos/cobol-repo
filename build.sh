#!/bin/bash
cd src/bank-application-frontend
yarn set version stable
yarn --version
set -e

yarn config set cacheFolder $(pwd)/.yarn-cache
yarn config set httpTimeout 600000

yarn install
yarn build package

./updateWebUI.sh

cd ../..
mvn clean package

# Characterization-test safety net: replay committed fixtures against goldens and
# fail the build on any behavioral diff (test/harness/RUNNER_DECISION.md, sec.7).
bash test/harness/ci-replay.sh
