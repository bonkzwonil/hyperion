# Hercules (SDL Hyperion) in a container
#
# Build:  docker build -t hercules .
# Run:    docker run -it --rm --cap-add SYS_NICE -p 3270:3270 -p 8081:8081 \
#                -v "$PWD/work:/hercules" hercules
#
# Put your hercules.cnf (and DASD images etc.) into the mounted /hercules
# directory. Any arguments given to "docker run" are passed to hercules,
# e.g. "docker run ... hercules -f myconf.cnf".
# --cap-add SYS_NICE lets Hercules set its thread priorities (optional).

########################################################################
# Build stage
########################################################################
FROM ubuntu:24.04 AS build

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        build-essential autoconf automake libtool libtool-bin autotools-dev \
        m4 libltdl-dev libbz2-dev zlib1g-dev \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY . .

RUN ./autogen.sh \
 && ./configure \
        --enable-cckd-bzip2 \
        --enable-het-bzip2 \
        --enable-optimization=yes \
        --prefix=/app \
 && make -j"$(nproc)" \
 && make install

########################################################################
# Runtime stage
########################################################################
FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends libbz2-1.0 zlib1g libltdl7 netbase \
 && rm -rf /var/lib/apt/lists/*

COPY --from=build /app /app
ENV PATH="/app/bin:${PATH}" \
    LD_LIBRARY_PATH="/app/lib:/app/lib/hercules"

WORKDIR /hercules
VOLUME ["/hercules"]

# 3270 = TN3270 console, 8081 = HTTP server (if configured)
EXPOSE 3270 8081

ENTRYPOINT ["hercules"]
CMD ["-f", "hercules.cnf"]
