import requests
import json

def test_api():
    try:
        r = requests.get("http://localhost:8000/api/v1/products", timeout=10)
        print(f"Status Code: {r.status_code}")
        data = r.json()
        print(f"Success: {data.get('success')}")
        products = data.get('data', [])
        print(f"Products count: {len(products)}")
        if products:
            print(f"First product: {products[0]['name']}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    test_api()
