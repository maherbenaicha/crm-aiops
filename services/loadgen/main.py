"""Générateur de trafic : simule des utilisateurs du CRM (environ 6 requêtes/s).

Sans trafic, il n'y a ni latence ni taux d'erreur à mesurer : les dashboards
restent vides et l'Anomaly Agent n'a rien à apprendre.
"""
import os
import random
import time

import httpx

RPS = float(os.getenv("RPS", "6"))
SERVICES = {
    "customer": os.getenv("CUSTOMER_URL", "http://customer-service:8001"),
    "sales": os.getenv("SALES_URL", "http://sales-service:8002"),
    "order": os.getenv("ORDER_URL", "http://order-service:8003"),
}


def one_request(client: httpx.Client) -> None:
    kind = random.choice(list(SERVICES))
    base = SERVICES[kind]
    write = random.random() < 0.05  # 5 % d'écritures, 95 % de lectures
    if kind == "customer":
        if write:
            n = random.randint(1, 10**6)
            client.post(f"{base}/customers", json={"name": f"client-{n}", "email": f"client{n}@example.com"})
        else:
            client.get(f"{base}/customers")
    elif kind == "sales":
        if write:
            client.post(f"{base}/opportunities", json={
                "customer_id": 1, "title": "Licence CRM", "amount": random.randint(100, 9000)})
        else:
            client.get(f"{base}/opportunities")
    else:
        if write:
            client.post(f"{base}/orders", json={
                "customer_id": 1, "product": "Licence", "quantity": random.randint(1, 5), "unit_price": 49.9})
        else:
            client.get(f"{base}/orders")


def main() -> None:
    print(f"[loadgen] {RPS} requêtes/s vers {list(SERVICES.values())}", flush=True)
    # Timeout court : si un service est lent (chaos), on n'attend pas indéfiniment
    with httpx.Client(timeout=10) as client:
        while True:
            start = time.monotonic()
            try:
                one_request(client)
            except httpx.HTTPError:
                pass  # service en panne : c'est justement ce qu'on veut mesurer
            time.sleep(max(0.0, random.expovariate(RPS) - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
