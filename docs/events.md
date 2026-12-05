# Каталог событий и команд RabbitMQ

## 1. Транспорт и соглашения

- **Broker:** RabbitMQ. Durable exchanges: `store.commands` (direct) и `store.events` (topic).
- **Очереди:** `inventory.commands`, `payment.commands`, `order.events`, `notification.events`; все очереди durable, сообщения persistent.
- Команды — повелительное действие одному владельцу (например, `inventory.reserve`). События — факт в прошедшем времени (например, `inventory.reserved`).
- Команды и события передаются в JSON. `messageId` уникален; `correlationId` связывает сообщения одной Saga; `causationId` указывает исходное сообщение.
- Потребитель использует Inbox/таблицу обработанных `messageId`; издатель использует Transactional Outbox. Повторная доставка безопасна.
- Повторы: экспоненциальная задержка с jitter (например, 1, 5, 15 минут), затем DLQ; для платёжных результатов предусмотрена сверка с провайдером.

## 2. Общая оболочка сообщения

```json
{
  "messageId": "88888888-8888-4888-8888-888888888888",
  "messageType": "inventory.reserved",
  "occurredAt": "2026-12-05T10:01:00Z",
  "schemaVersion": 1,
  "correlationId": "33333333-3333-4333-8333-333333333333",
  "causationId": "99999999-9999-4999-8999-999999999999",
  "payload": {"orderId": "33333333-3333-4333-8333-333333333333", "reservationId": "44444444-4444-4444-8444-444444444444", "expiresAt": "2026-12-05T10:16:00Z"}
}
```

Для команд `messageType` имеет значение `inventory.reserve`, `inventory.release`, `payment.create` или `payment.refund`; для событий — `inventory.reserved`, `inventory.reservation-failed`, `inventory.released`, `payment.succeeded`, `payment.failed`, `refund.completed`, `order.confirmed`, `order.cancelled`, `notification.sent`, `notification.failed`.

## 3. Реестр сообщений

| Exchange | Routing key | Тип | Издатель | Подписчик / очередь | Payload (обязательные поля) |
|---|---|---|---|---|---|
| `store.commands` | `inventory.reserve` | Команда | order-service | inventory-service / `inventory.commands` | `orderId`, `items[{productId,quantity}]` |
| `store.commands` | `inventory.release` | Команда | order-service | inventory-service / `inventory.commands` | `orderId`, `reason` |
| `store.events` | `inventory.reserved` | Событие | inventory-service | order-service / `order.events` | `orderId`, `reservationId`, `expiresAt` |
| `store.events` | `inventory.reservation-failed` | Событие | inventory-service | order-service / `order.events` | `orderId`, `reason`, `unavailableItems[]` |
| `store.events` | `inventory.released` | Событие | inventory-service | order-service / `order.events` | `orderId`, `reservationId`, `releasedAt` |
| `store.commands` | `payment.create` | Команда | order-service | payment-service / `payment.commands` | `orderId`, `amount`, `currency` |
| `store.commands` | `payment.refund` | Команда | order-service | payment-service / `payment.commands` | `paymentId`, `reason` |
| `store.events` | `refund.completed` | Событие | payment-service | order-service / `order.events` | `paymentId`, `orderId`, `refundId`, `amount`, `completedAt` |
| `store.events` | `payment.succeeded` | Событие | payment-service | order-service / `order.events` | `orderId`, `paymentId`, `amount`, `currency`, `providerTransactionId` |
| `store.events` | `payment.failed` | Событие | payment-service | order-service / `order.events` | `orderId`, `paymentId`, `failureCode`, `reason` |
| `store.events` | `order.confirmed` | Событие | order-service | notification-service / `notification.events` | `orderId`, `recipient`, `totalAmount`, `currency` |
| `store.events` | `order.cancelled` | Событие | order-service | notification-service / `notification.events` | `orderId`, `recipient`, `reason` |
| `store.events` | `notification.sent` | Событие | notification-service | order-service (опционально) | `notificationId`, `orderId`, `sentAt` |
| `store.events` | `notification.failed` | Событие | notification-service | мониторинг / DLQ | `notificationId`, `orderId`, `failureReason` |

## 4. Схемы payload

- `inventory.reserve`: `orderId: uuid`, `items: [{productId: uuid, quantity: integer >= 1}]`.
- `inventory.release`: `orderId: uuid`, `reason: string`.
- `inventory.reserved`: `orderId: uuid`, `reservationId: uuid`, `expiresAt: date-time`.
- `inventory.reservation-failed`: `orderId: uuid`, `reason: string`, `unavailableItems: [{productId: uuid, requested: integer, available: integer}]`.
- `payment.create`: `orderId: uuid`, `amount: number > 0`, `currency: ISO-4217`.
- `payment.refund`: `paymentId: uuid`, `reason: string`.
- `refund.completed`: `paymentId: uuid`, `orderId: uuid`, `refundId: uuid`, `amount: number`, `completedAt: date-time`.
- `payment.succeeded`: `orderId: uuid`, `paymentId: uuid`, `amount: number`, `currency: string`, `providerTransactionId: string`.
- `payment.failed`: `orderId: uuid`, `paymentId: uuid`, `failureCode: string`, `reason: string`.
- `order.confirmed`: `orderId: uuid`, `recipient: email`, `totalAmount: number`, `currency: string`.
- `order.cancelled`: `orderId: uuid`, `recipient: email`, `reason: string`.

## 5. Правила обработки и согласованности

1. Команда `inventory.reserve` выполняется одной локальной транзакцией: блокировка/условное обновление остатков, создание резерва и запись `inventory.reserved` в Outbox.
2. Повтор команды с тем же `correlationId` возвращает прежний результат, а не создаёт второй резерв.
3. `payment.create` использует `Idempotency-Key = orderId + attempt`; повтор не инициирует повторное списание.
4. `payment.succeeded` и `payment.failed` применяются только если заказ ожидает оплату. Повторные и запоздавшие события не меняют уже финализированный заказ.
5. Если оплата прошла после истечения/отмены заказа, order-service инициирует `payment.refund`. Заказ остаётся `REFUND_PENDING` до события `refund.completed`.
6. Ошибка отправки email не откатывает заказ: notification-service повторяет доставку и помещает исчерпавшие лимит сообщения в DLQ.
