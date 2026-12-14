package com.acme.shop.web;
import com.acme.shop.service.OrderService;
import com.acme.shop.domain.Order;
@RestController
@RequestMapping("/orders")
public class OrderController {
  @GetMapping("/{id}") public Order get() { return null; }
  @PostMapping public Order create() { return null; }
}
