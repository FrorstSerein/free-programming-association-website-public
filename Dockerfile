FROM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./frontend
COPY tools/build.mjs ./tools/build.mjs
COPY *.js styles.css ./
COPY site-build ./site-build
RUN npm run check:build

FROM rust:1.100-slim-bookworm@sha256:47145dcd375f5f2a29b245a79009b5a341c6001cf42e9bff5f5e5ab9f4abf16a AS rust-build
WORKDIR /build
COPY gateway/Cargo.toml gateway/Cargo.lock ./
COPY gateway/src ./src
RUN cargo build --release --locked

FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c AS gateway
COPY --from=rust-build /build/target/release/association-gateway /usr/local/bin/association-gateway
USER 10001:10001
ENTRYPOINT ["/usr/local/bin/association-gateway"]

FROM caddy:2.11-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS edge
COPY ops/Caddyfile.compose /etc/caddy/Caddyfile

FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254 AS api
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt \
 && mkdir -p /data && chown 10001:10001 /data
COPY *.py *.html *.js *.css favicon.ico site-content-seed.json ./
COPY assets ./assets
COPY --from=frontend /build/site-build ./site-build
USER 10001:10001
CMD ["python","-m","uvicorn","association_api:app","--host","0.0.0.0","--port","8870","--no-proxy-headers","--no-access-log"]
