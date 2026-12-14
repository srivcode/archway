import anthropic
from kafka import KafkaConsumer
from agent.tools import refund

client = anthropic.Anthropic()
consumer = KafkaConsumer('orders.placed')

if __name__ == "__main__":
    for msg in consumer:
        refund(msg)
