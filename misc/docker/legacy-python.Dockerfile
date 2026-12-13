FROM python:3.2.6

ARG PYTHON_SERIES

# hadolint ignore=DL3010
COPY python-src.tgz /tmp/python-src.tgz

RUN mkdir -p /usr/src/python
WORKDIR /usr/src/python

# Set SVNVERSION such that make does not split the base image's svnversion output into multiple
# compiler arguments, and yield a GCC error.
RUN tar -xzf /tmp/python-src.tgz --strip-components=1 \
 && ./configure --prefix=/opt/python${PYTHON_SERIES} \
 && make SVNVERSION='echo unknown' -j"$(nproc)" \
 && make SVNVERSION='echo unknown' install \
 && rm -rf /usr/src/python /tmp/python-src.tgz

WORKDIR /

ENV PATH=/opt/python${PYTHON_SERIES}/bin:${PATH}

RUN ln -sf /opt/python${PYTHON_SERIES}/bin/python${PYTHON_SERIES} \
           /opt/python${PYTHON_SERIES}/bin/python3 \
 && ln -sf /opt/python${PYTHON_SERIES}/bin/python${PYTHON_SERIES} \
           /opt/python${PYTHON_SERIES}/bin/python \
 && python -V
