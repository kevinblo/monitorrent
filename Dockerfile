# Ubuntu fonts are not packaged in Debian, take them from the Ubuntu pool.
# Checksums pin the exact files: the download is outside of the Debian trust chain.
FROM debian:trixie-slim AS download

RUN apt-get update && apt-get install -y --no-install-recommends wget ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /deb
RUN wget -O /deb/fonts-ubuntu_0.83-2_all.deb           https://mirrors.kernel.org/ubuntu/pool/main/f/fonts-ubuntu/fonts-ubuntu_0.83-2_all.deb && \
    wget -O /deb/ttf-ubuntu-font-family_0.83-2_all.deb https://mirrors.kernel.org/ubuntu/pool/universe/f/fonts-ubuntu/ttf-ubuntu-font-family_0.83-2_all.deb && \
    echo "54f23dd5523540918632ca4dba85997e810a8a06dea157e36726a5fd657368db  /deb/fonts-ubuntu_0.83-2_all.deb" | sha256sum -c - && \
    echo "0f6c59e716a0f95bc2e7a50093a0931994807fdf33b8177e6a3d80c4cfd2b750  /deb/ttf-ubuntu-font-family_0.83-2_all.deb" | sha256sum -c -

FROM node:26-trixie-slim AS build
WORKDIR /app
COPY ./package.json /app/
RUN npm install --no-audit --no-fund
COPY . /app
RUN npx gulp release

FROM scratch AS export
COPY --from=build /app/monitorrent-*.zip .

FROM python:3.15-slim-trixie
LABEL maintainer="Alexander Puzynia <werwolf.by@gmail.com>"

# For docker layers caching it is better to install Playwright first with all dependencies
COPY --from=download /deb /deb
RUN dpkg -i /deb/fonts-ubuntu_0.83-2_all.deb && \
    dpkg -i /deb/ttf-ubuntu-font-family_0.83-2_all.deb && \
    rm -rf /deb/*.deb && \
    pip install --no-cache-dir playwright==1.64.0 && \
    playwright install --with-deps firefox && \
    rm -rf /var/lib/apt/lists/*

# requirements.txt is changed not often and again for caching let's install it first
COPY requirements.txt /var/www/monitorrent/
RUN pip install --no-cache-dir -r /var/www/monitorrent/requirements.txt

# Copy update application
COPY --from=build /app/dist /var/www/monitorrent

WORKDIR /var/www/monitorrent

EXPOSE 6687

CMD ["python", "server.py"]
