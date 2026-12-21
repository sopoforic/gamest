# Stage shape: base -> build -> dev-deps -> dev / final.
#   dev-deps: toolchain only (no app code), so editing code never invalidates
#             it or anything built on it.
#   dev:      dev-deps + app code, self-contained.
#   final:    production image.
#   web:      the experimental web server (gamest_web).

FROM python:3.14-slim AS base
# The slim images leave out the Tcl/Tk libraries that tkinter links against.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tk \
    && rm -rf /var/lib/apt/lists/*

FROM base AS build
RUN python3 -m venv /pyenv
ENV PATH="/pyenv/bin:$PATH"
RUN --mount=type=cache,target=/root/.cache python3 -m pip install -U pip wheel hatch uv

FROM build AS dev-deps
# For running the GUI headless: xvfb-run needs xauth, which is only recommended.
RUN apt-get update \
    && apt-get install -y --no-install-recommends xauth xvfb \
    && rm -rf /var/lib/apt/lists/*

FROM dev-deps AS dev
COPY . /workspace
WORKDIR /workspace
RUN hatch env create

FROM build AS final
COPY . /src
RUN --mount=type=cache,target=/root/.cache python3 -m pip install /src

# Experimental: no authentication, so serve it only on a trusted network.
# The database is kept in /root/.local/share/gamest: mount a volume there.
FROM build AS web
COPY . /src
RUN --mount=type=cache,target=/root/.cache python3 -m pip install "/src[web]"
EXPOSE 8000
CMD ["gunicorn", "-b", "0.0.0.0:8000", "gamest_web.app:app"]
