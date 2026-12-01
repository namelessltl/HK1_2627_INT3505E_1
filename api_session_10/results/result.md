# Lab1
### api healthz

![](<1.png>)

### pytest

![](<2.png>)

### bulid docker

![](<build docker.png>)

### cicd

![](<cicd.png>)

# Lab02

1. Không có token → 401

![](<2 401 no token.png>)

2. Token sai → 401

![](<2 401 wrong token.png>)

3. Token đúng, dữ liệu đúng → 201

![](<201.png>)

4. Tên rỗng → 400

![](<400.png>)

### Lab03


`/metrics` do `prometheus_flask_exporter` sinh ra:
![alt text](5.png)

Prometheus scrape được app (UP):
![alt text](3.png)


Dashboard Grafana 4 panel RED:
![alt text](4.png)

Gọi `/slow` liên tục, p95 > 1s nên alert `ApiP95High` chuyển Firing:
![alt text](6.png)