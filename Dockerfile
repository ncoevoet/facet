# Defaults to the CUDA runtime (the local `docker build` / `docker compose build`
# path). The published CPU image overrides BASE_IMAGE to a slim base and flips
# STRIP_TORCH/INSTALL_CUML; the published legacy CUDA image overrides BASE_IMAGE
# and REQUIREMENTS_LOCK — see .github/workflows/docker-publish.yml.
# The default is the CUDA 12.8 build because its torch ships sm_75...sm_120
# cubins, and sm_120 is what makes Blackwell (RTX 50-series) run a kernel at all
# — the 12.6 build stops at sm_90 and died with "no kernel image is available for
# execution on the device" (issue #119). The same wheel DROPS sm_50/sm_60/sm_70,
# so Maxwell / Pascal / Volta cards need the legacy variant
# (pytorch/pytorch:2.6.0-cuda12.6-cudnn9-runtime, sm_50...sm_90). Verified by
# reading torch._C._cuda_getArchFlags() inside each base image.
# Must be declared before the FIRST FROM to be usable as a later stage's default.
ARG BASE_IMAGE=pytorch/pytorch:2.11.0-cuda12.8-cudnn9-runtime

# ---- Stage 1: Build Angular client ----
# Same Node major the CI verifies the client with (ci.yml, .nvmrc), so a
# bundling difference between majors cannot surface only in the published
# image. Pinned to an exact patch, not the floating node:24-alpine: that tag is
# republished with whatever npm it ships, and the npm 10.9.8 node:22-alpine
# carried on 2026-08-22 could not resolve this dependency graph at all.
FROM node:24.24.0-alpine AS client-build

WORKDIR /app/client
# `npm ci` installs the locked transitive graph instead of re-resolving it from
# the registry, so a build here yields the tree that was tested rather than
# whatever was published since.
COPY client/package.json client/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY client/ ./
RUN npx ng build

# ---- Stage 2: Python runtime ----
FROM ${BASE_IMAGE}

# STRIP_TORCH=1 (default, CUDA base): torch/torchvision are NOT installed here —
# the CUDA base image already ships them, and the lock files below are
# pre-stripped freezes that omit torch/torchvision/nvidia-*/triton for exactly
# that reason (see the comment on the COPY below).
# STRIP_TORCH=0 (slim/CPU base): the base image has no torch at all, so install
# it explicitly from the CPU wheel index — pulling it from PyPI unpinned would
# resolve the full CUDA wheels and blow the CPU image's size target.
ARG STRIP_TORCH=1
# INSTALL_CUML=1 (default, CUDA base): install RAPIDS cuML for GPU-accelerated
# face clustering (~5.75 GB, the largest single layer).
# INSTALL_CUML=0 (CPU base): skip it entirely — face clustering already falls
# back to CPU HDBSCAN (face_clustering.use_gpu="auto") when no CUDA device is
# present, so the CPU image needs none of this.
ARG INSTALL_CUML=1
# REQUIREMENTS_LOCK selects WHICH lock to install, because the two CUDA bases
# cannot share one. A pinned sympy that does not satisfy the BASE IMAGE's torch
# makes pip resolve the conflict by replacing that torch with a PyPI build: torch
# 2.6.0 requires sympy==1.13.1 exactly, torch 2.11.0 requires sympy>=1.13.3, and
# a `pip install --dry-run` of the legacy lock against the 2.11.0 base plans
# torch 2.6.0 + the CUDA 12.4 nvidia-* wheels — i.e. it silently throws away the
# base image's CUDA stack, which is the failure requirements.lock.txt exists to
# prevent, running backwards.
#   requirements.lock.txt        -> torch 2.11.0 CUDA base AND the slim CPU base
#   requirements.legacy.lock.txt -> pytorch/pytorch:2.6.0-cuda12.6-cudnn9-runtime
ARG REQUIREMENTS_LOCK=requirements.lock.txt
# FACET_LICENSING=default (the default) installs the RESTRICTED lock too
# (insightface, pyiqa and what only they need: non-commercial licence terms) so
# behaviour is unchanged. FACET_LICENSING=commercial skips it and bakes
# FACET_LICENSING_MODE=commercial into the image environment (see the ENV below).
# The restricted lock is derived from REQUIREMENTS_LOCK, so the pair cannot drift:
#   requirements.lock.txt        -> requirements.restricted.lock.txt
#   requirements.legacy.lock.txt -> requirements.legacy.restricted.lock.txt
# The restricted locks pin the CPU `onnxruntime` that insightface requires; the CUDA
# variants replace it with onnxruntime-gpu in the same step (see ORT_GPU_VERSION below).
ARG FACET_LICENSING=default
# ORT_GPU_VERSION is the onnxruntime-gpu the CUDA variants end up with (issue #229).
# 1.26.0 is the LAST CUDA 12 build: 1.27 and later are CUDA 13 builds that need CUDA 13
# libraries, which neither CUDA 12 base provides, so they list CUDAExecutionProvider and
# then fall back to the CPU when a session is created. Deliberately not in a requirements
# file: Dependabot bumps minors and would move it onto a CUDA 13 build. It moves together
# with BASE_IMAGE; tests/test_onnx_runtime_install_consistency.py checks it against
# utils/onnx_runtime.py. Unused on the CPU variant and in the commercial image.
ARG ORT_GPU_VERSION=1.26.0
# MEDIAPIPE_VERSION is the MediaPipe the face-landmarker blendshapes (eyes, smile) run on
# (issue #611). Keep it equal to install.sh and analyzers/face_blendshapes.py;
# tests/test_mediapipe_pin_consistency.py checks that. Do not raise it: newer wheels send
# usage statistics to Google and cannot be told not to (google-ai-edge/mediapipe#6291).
ARG MEDIAPIPE_VERSION=0.10.33

WORKDIR /app

# System dependencies. exiftool is NOT taken from apt: exiftool 13.23-13.27
# rewrites an XMP sidecar carrying darktable edit history into malformed XML
# (issue #176) and Debian trixie ships 13.25, so the slim CPU image would
# corrupt sidecars. It is pure Perl, so only `perl` is needed here (the full
# package, for the core modules exiftool loads, e.g. Time::Local, Compress::Zlib).
# libgles2 + libegl1: libmediapipe.so (mediapipe/tasks/c) has NEEDED libGLESv2.so.2
# and libEGL.so.1, and without them the face landmarker dies at load (issue #611).
RUN apt-get update && apt-get install -y --no-install-recommends \
    perl \
    libgl1 \
    libglib2.0-0 \
    libgles2 \
    libegl1 \
    gosu \
    && rm -rf /var/lib/apt/lists/*

# Pinned exiftool release, verified by checksum. Must stay >= 13.28 (the
# first release after the 13.23-13.27 corruption); processing/xmp_export.py
# refuses to write sidecars with an affected version and the CI smoke test
# checks the version. ADD --checksum needs BuildKit (the default builder).
ARG EXIFTOOL_VERSION=13.69
ARG EXIFTOOL_SHA256=f22f980406a36d4bcdc3ff851d62678d784d2d5406ff12a12c1f675aae926b33
ADD --checksum=sha256:${EXIFTOOL_SHA256} \
    https://github.com/exiftool/exiftool/archive/refs/tags/${EXIFTOOL_VERSION}.tar.gz /tmp/exiftool.tar.gz
RUN mkdir -p /opt/exiftool \
    && tar -xzf /tmp/exiftool.tar.gz -C /opt/exiftool --strip-components=1 \
       "exiftool-${EXIFTOOL_VERSION}/exiftool" "exiftool-${EXIFTOOL_VERSION}/lib" \
    && ln -s /opt/exiftool/exiftool /usr/local/bin/exiftool \
    && rm -f /tmp/exiftool.tar.gz

# Python dependencies — pinned lock for a reproducible, self-contained image.
# Each lock is a pip freeze from a validated container (every version tested
# working end-to-end) with torch/torchvision + nvidia-*/triton stripped, since
# the CUDA base image already provides them, and without developer tools
# Facet never uses. This makes the image "sticky": it
# does not float to newer, untested releases (e.g. transformers 5.3 once broke
# the Qwen3.5 batched tagger until the padding fix landed).
# Regenerate a lock from a good build of THAT VARIANT, never by copying the
# other one — each is valid only against its own base image's torch:
#   docker compose ... exec facet pip freeze --all | grep -ivEf build-tools/docker-lock-excludes.txt > requirements.lock.txt
# and, from a container built with BASE_IMAGE=pytorch/pytorch:2.6.0-cuda12.6-cudnn9-runtime,
# the same command redirected to requirements.legacy.lock.txt instead.
# The optional extended-IQA tier (scoring_config.json "iqa_extended") is OFF by
# default and intentionally NOT installed here (see docs/CONFIGURATION.md).
# BOTH locks are COPYed, with literal paths rather than ${REQUIREMENTS_LOCK}:
# ci.yml's "Forbid Dockerfile COPY of untracked paths" gate greps this file
# textually and runs `git ls-files` on every COPY source, so a build-arg source
# would not resolve there. The unused one costs ~4 KB.
COPY requirements.lock.txt requirements.legacy.lock.txt ./
COPY requirements.restricted.lock.txt requirements.legacy.restricted.lock.txt ./
# CPU base only: the image ships no torch at all, so install it up front from
# the CPU wheel index before anything in the lock can pull in a CUDA build
# transitively.
# Pinned to the default CUDA base image's torch, so the CPU and CUDA images run
# the same release and a rebuild cannot drift.
# The trailing python call records the torch this image is SUPPOSED to end up
# with — the base image's on a CUDA base, the one just installed on the CPU base
# — so the guard after the lock install can prove pip did not replace it.
ARG CPU_TORCH_VERSION=2.11.0
ARG CPU_TORCHVISION_VERSION=0.26.0
RUN if [ "$STRIP_TORCH" = "0" ]; then \
        pip install --no-cache-dir --break-system-packages "torch==${CPU_TORCH_VERSION}" "torchvision==${CPU_TORCHVISION_VERSION}" --index-url https://download.pytorch.org/whl/cpu ; \
    fi \
    && python -c 'import pathlib, torch; pathlib.Path("/tmp/intended-torch").write_text(torch.__version__)'
# --break-system-packages: the CUDA 12.8 base is Ubuntu 24.04 and ships
# /usr/lib/python3.12/EXTERNALLY-MANAGED, so PEP 668 makes a plain `pip install`
# abort with "externally-managed-environment". A single-purpose image has no
# distro package manager competing for these packages, and a venv would only
# hide the base image's own torch. Accepted as a no-op by the pip in both other
# bases (24.3.1 conda / 25.0.1 slim), neither of which carries that marker.
RUN pip install --no-cache-dir --break-system-packages -r "${REQUIREMENTS_LOCK}"
# CPU base only: OpenVINO, which finds the subject on the CPU. Its two pins are in the file, not in
# the lock, which the CUDA image shares and does not need them. The shell has no `set -e`: the
# install is inside the if, so a failure fails the build.
COPY requirements.cpu.txt ./
RUN if [ "$STRIP_TORCH" = "0" ]; then \
        pip install --no-cache-dir --break-system-packages -r requirements.cpu.txt ; \
    fi
# Restricted (non-commercial) packages: installed by default, skipped when
# FACET_LICENSING=commercial. Same pip flags, and still BEFORE the torch guard
# below so that guard covers this install too.
# The restricted locks pin the CPU `onnxruntime` that insightface requires, which is
# right for the CPU image and wrong for the CUDA ones: the CPU and GPU distributions
# share one onnxruntime/ tree and the last install wins (issue #229). So on a CUDA torch
# on x86_64 both are uninstalled and onnxruntime-gpu is installed in their place, LAST.
# The condition is "torch is a CUDA build", true on both CUDA bases and false on the slim
# CPU base (STRIP_TORCH=0), plus x86_64 because PyPI has no CUDA 12 onnxruntime-gpu wheel
# for any other architecture. The shell has no `set -e`, so every command in the swap is
# &&-chained or inside the final if: a failed install must fail the build, not be skipped.
RUN case "$(printf %s "$FACET_LICENSING" | tr '[:upper:]' '[:lower:]')" in \
        commercial) restricted=0 ;; \
        default|"") restricted=1 ;; \
        *) echo "FACET_LICENSING must be commercial or default, got: $FACET_LICENSING" >&2 ; exit 1 ;; \
    esac ; \
    if [ "$restricted" = 1 ]; then \
        pip install --no-cache-dir --break-system-packages -r "${REQUIREMENTS_LOCK%.lock.txt}.restricted.lock.txt" \
        && if python -c 'import sys, torch; sys.exit(0 if torch.version.cuda else 1)' && [ "$(uname -m)" = x86_64 ]; then \
            pip uninstall -y --break-system-packages onnxruntime onnxruntime-gpu \
            && pip install --no-cache-dir --break-system-packages "onnxruntime-gpu==${ORT_GPU_VERSION}" ; \
        else \
            echo "Keeping CPU onnxruntime: onnxruntime-gpu needs a CUDA build of torch and an x86_64 host (machine: $(uname -m))" ; \
        fi ; \
    fi
# MediaPipe (Apache-2.0, so both licensing modes), still BEFORE the torch guard below.
# --no-deps: its declared opencv-contrib-python would double-install the cv2 namespace
# against opencv-python; its real runtime deps absl-py, flatbuffers and matplotlib are in the locks.
# The pinned 0.10.33 has only a manylinux_2_28_x86_64 wheel and no sdist, so other architectures skip
# it (the doctor then reports it missing and faces fall back to landmark-geometry scores).
# The shell has no `set -e`: the install is inside the if, so a failure fails the build.
RUN if [ "$(uname -m)" = x86_64 ]; then \
        pip install --no-cache-dir --break-system-packages --no-deps "mediapipe==${MEDIAPIPE_VERSION}" ; \
    else \
        echo "Skipping mediapipe: ${MEDIAPIPE_VERSION} has only an x86_64 wheel (machine: $(uname -m))" ; \
    fi
# Nothing else makes BASE_IMAGE and REQUIREMENTS_LOCK move together, and a
# mismatched pair does not fail the install above — it silently swaps the torch
# the image is built around: requirements.lock.txt over the 12.6 base resolves
# torch 2.13.0 + CUDA 13 wheels, and requirements.legacy.lock.txt over the CPU
# base resolves torch 2.6.0 + 13 CUDA 12.4 wheels (the 8.81 GB "CPU" image that
# shipped as :latest). Both build clean and then cannot run on the hardware the
# tag promises, so assert it here rather than discover it on a user's card.
RUN REQUIREMENTS_LOCK="$REQUIREMENTS_LOCK" STRIP_TORCH="$STRIP_TORCH" python -c 'import os, pathlib, torch; \
marker = pathlib.Path("/tmp/intended-torch"); \
intended = marker.read_text(); \
lock = os.environ["REQUIREMENTS_LOCK"]; \
strip = os.environ["STRIP_TORCH"]; \
assert torch.__version__ == intended, f"{lock} replaced this image torch {intended} with {torch.__version__}: BASE_IMAGE and REQUIREMENTS_LOCK must move together"; \
assert (torch.version.cuda is None) == (strip == "0"), f"STRIP_TORCH={strip} but torch {torch.__version__} reports CUDA {torch.version.cuda}"; \
marker.unlink()'

# GPU face clustering (RAPIDS cuML). Baked in so the GPU profiles (8gb/12gb/16gb/24gb)
# use cuML HDBSCAN via face_clustering.use_gpu="auto"; the legacy profile forces
# CPU clustering (faces/clusterer.py) and the clusterer also falls back to CPU
# when no CUDA device is present. RAPIDS wheels come from the NVIDIA index. This
# is by far the largest single add to the image (~5.75 GB); pinned for reproducibility.
# Installed unconstrained: cuML pins numba<0.65 (the lock has 0.65.1 via pyiqa) and
# pulls newer nvidia-cuda-* 12.9 wheels. Validated that torch + pyiqa still work after.
# Stays cuml-cu12 on the 12.8 base: 12.8 is still CUDA 12, and the cu12 wheels
# already override the base's nvidia-cuda-* with 12.9 ones either way.
# Skipped on the CPU image (INSTALL_CUML=0) — see the ARG comment above.
RUN if [ "$INSTALL_CUML" = "1" ]; then \
        pip install --no-cache-dir --break-system-packages --extra-index-url https://pypi.nvidia.com cuml-cu12==26.6.0 ; \
    fi

# Copy built Angular client
COPY --from=client-build /app/client/dist/client/browser client/dist/client/browser

# Copy Python source code
COPY api/ api/
COPY analyzers/ analyzers/
COPY comparison/ comparison/
COPY config/ config/
COPY db/ db/
COPY exiftool/ exiftool/
COPY faces/ faces/
COPY i18n/ i18n/
COPY models/ models/
COPY optimization/ optimization/
COPY processing/ processing/
COPY utils/ utils/
COPY plugins/ plugins/
COPY storage/ storage/
COPY sync/ sync/
COPY validation/ validation/
COPY facet.py cli_args.py config_resolve.py int_affinity.py licensing.py metric_columns.py tag_query.py score_presence.py library_telemetry.py database.py viewer.py tag_existing.py validate_db.py calibrate.py diagnostics.py ./
# No scoring_config.json is baked. The sanitized defaults ride along inside the
# `config` PYTHON PACKAGE that COPY config/ config/ above already brings, and an
# absent config file that nobody NAMED resolves to exactly those — so `docker run`
# without compose (or any other use of this image that skips the mount) still gets
# a working, preconfigured install, with no file to go stale against the package.
# docker-entrypoint.sh seeds the /config bind mount docker-compose.yml points
# FACET_CONFIG at with a near-empty override (carrying a generated viewer.edition_password
# only when FACET_CONFIG names the seed, as compose does); /app/scoring_config.json exists only if
# an operator mounted their own there, which is the upgrade path the entrypoint
# carries across rather than resetting. That mount lands at /config, not
# /app/config: the latter is the package directory, and a mount there would
# shadow it — the defaults included.
COPY pyproject.toml ./

COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
# The runtime UID/GID is pinned to 1000 explicitly, not left to useradd. Ubuntu
# 24.04 — what the CUDA 12.8 base is built on — already ships `ubuntu` at
# 1000:1000, so a bare useradd lands on 1001, while the conda 12.6 base and
# python:3.12-slim have nothing at 1000 and give 1000. That divergence is silent
# and destructive across a `docker compose pull` of an existing GPU install: the
# entrypoint's chown is deliberately NON-recursive, so files already inside the
# bind mounts keep UID 1000 and mode 0644, a 1001 process lands in the `other`
# class, and the SQLite DB opens read-only. The same chown then retargets the
# operator's own host ./data, ./storage and ./config to 1001, and /data/photos —
# never chowned at all — loses write access for XMP sidecar export and
# /api/cull/apply. Freeing 1000 first is a no-op on the two bases that have
# nobody there; on Ubuntu the distro user owns only its own 4-file home.
RUN if getent passwd 1000 >/dev/null; then userdel --remove "$(getent passwd 1000 | cut -d: -f1)"; fi \
    && if getent group 1000 >/dev/null; then groupdel "$(getent group 1000 | cut -d: -f1)"; fi \
    && groupadd --gid 1000 facet \
    && useradd --uid 1000 --gid 1000 --create-home --shell /bin/bash facet \
    && mkdir -p /app/data \
    && chown -R facet:facet /app \
    && sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh \
    && chmod +x /usr/local/bin/docker-entrypoint.sh

# Pin HOME so the HuggingFace / InsightFace caches are deterministic. They pick
# their dir from os.path.expanduser("~"), which is $HOME when set and otherwise
# the passwd home. The entrypoint's privilege drop (setpriv) does not reset
# $HOME, so without this the cache landed in /root or /home/facet depending on
# the environment's inherited $HOME — and the bind mounts only catch one of them.
ENV HOME=/home/facet

# Licensing mode for the whole image. "default" is the no-override value; the
# config layer reads FACET_LICENSING_MODE and, when it is "commercial", forces
# licensing.mode regardless of the mounted scoring_config.json.
ENV FACET_LICENSING_MODE=${FACET_LICENSING}

# The source this image was built from (for example "local/test@dc6cb38b"), shown
# beside the release version in the viewer's user menu. Empty for a plain build.
ARG FACET_BUILD=
ENV FACET_BUILD=${FACET_BUILD}

EXPOSE 5000

# Entrypoint fixes ownership of the writable bind mounts (created root-owned by
# the Docker daemon) then drops to the unprivileged "facet" user.
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["python", "viewer.py", "--production"]
