from mcp.server.fastmcp import FastMCP
import httpx

mcp = FastMCP("shop")
API = "http://api:8080"

@mcp.tool()
def lookup_order(order_id: str) -> dict:
    return httpx.get(f"{API}/orders/{order_id}").json()

@mcp.tool()
def delete_order(order_id: str) -> None:
    httpx.delete(f"{API}/orders/{order_id}")

if __name__ == "__main__":
    mcp.run()
