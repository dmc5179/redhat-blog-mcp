FROM registry.access.redhat.com/ubi9/python-312-minimal

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY rhdp_blog_search.py server.py ./

ENTRYPOINT ["python", "server.py"]
