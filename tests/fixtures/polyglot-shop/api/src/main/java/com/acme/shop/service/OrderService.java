package com.acme.shop.service;
import com.acme.shop.repo.OrderRepository;
import com.acme.shop.domain.Order;
public class OrderService {
  void place(Order o) { kafkaTemplate.send("orders.placed", o); }
}
