from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, EmailStr, Field
app = FastAPI(title="Customer Service")

class Customer(BaseModel):
    name: str = Field(min_length=1)
    email: EmailStr
    phone: str | None = None

customers: dict[int, dict] = {}
next_id = 1

@app.get("/health")
def health():
    return {"status": "UP", "service": "customer-service"}

@app.post("/customers", status_code=201)
def create_customer(c: Customer):
    global next_id
    customer = {"id": next_id, **c.model_dump()}
    customers[next_id] = customer
    next_id += 1
    return customer

@app.get("/customers")
def list_customers():
    return list(customers.values())

@app.get("/customers/{customer_id}")
def get_customer(customer_id: int):
    if customer_id not in customers:
        raise HTTPException(status_code=404, detail="Client introuvable")
    return customers[customer_id]