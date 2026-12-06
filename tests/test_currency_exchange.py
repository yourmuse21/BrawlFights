import asyncio
import unittest
from database.queries import exchange_currency, purchase_starr_drop, InsufficientFundsError


class _Transaction:
    async def __aenter__(self):
        return self
    async def __aexit__(self, exc_type, exc, tb):
        return False


class _Connection:
    def __init__(self):
        self.balances = {"coins": 250, "gems": 12}
        self.logs = []
        self.next_drop_id = 101
    def transaction(self):
        return _Transaction()
    async def fetchval(self, query, user_id, amount=None):
        if query.startswith("UPDATE players SET gems=gems-$2"):
            if self.balances["gems"] < amount: return None
            self.balances["gems"] -= amount
            return self.balances["gems"]
        if query.startswith("UPDATE players SET coins=coins-$2"):
            if self.balances["coins"] < amount: return None
            self.balances["coins"] -= amount
            return self.balances["coins"]
        if query.startswith("UPDATE players SET coins=coins+$2"):
            self.balances["coins"] += amount
            return self.balances["coins"]
        if query.startswith("UPDATE players SET gems=gems+$2"):
            self.balances["gems"] += amount
            return self.balances["gems"]
        if query.startswith("INSERT INTO starr_drops"):
            drop_id = self.next_drop_id
            self.next_drop_id += 1
            return drop_id
        if query.startswith("SELECT EXISTS"):
            return True
        raise AssertionError(query)
    async def execute(self, query, *args):
        self.logs.append(args)


class _Acquire:
    def __init__(self, connection): self.connection = connection
    async def __aenter__(self): return self.connection
    async def __aexit__(self, exc_type, exc, tb): return False


class _Pool:
    def __init__(self): self.connection = _Connection()
    def acquire(self): return _Acquire(self.connection)


class CurrencyExchangeTests(unittest.TestCase):
    def test_one_gem_exchanges_for_ten_coins(self):
        pool = _Pool()
        result = asyncio.run(exchange_currency(pool, 1, "gems", 1))
        self.assertEqual(pool.connection.balances, {"coins": 260, "gems": 11})
        self.assertEqual((result["spent"], result["received"]), (1, 10))
        self.assertEqual(len(pool.connection.logs), 2)

    def test_ten_coins_exchange_for_one_gem(self):
        pool = _Pool()
        result = asyncio.run(exchange_currency(pool, 1, "coins", 10))
        self.assertEqual(pool.connection.balances, {"coins": 240, "gems": 13})
        self.assertEqual((result["spent"], result["received"]), (10, 1))

    def test_coin_exchange_requires_multiple_of_ten(self):
        with self.assertRaises(ValueError):
            asyncio.run(exchange_currency(_Pool(), 1, "coins", 11))

    def test_insufficient_balance_does_not_credit_other_currency(self):
        pool = _Pool()
        with self.assertRaises(InsufficientFundsError):
            asyncio.run(exchange_currency(pool, 1, "gems", 100))
        self.assertEqual(pool.connection.balances, {"coins": 250, "gems": 12})


class StarrDropPurchaseTests(unittest.TestCase):
    def test_purchase_debits_ten_gems_and_creates_drop(self):
        pool = _Pool()
        result = asyncio.run(purchase_starr_drop(pool, 1))
        self.assertEqual(result, {"drop_id": 101, "gems": 2})
        self.assertEqual(pool.connection.balances["gems"], 2)
        self.assertEqual(len(pool.connection.logs), 1)

    def test_purchase_fails_without_enough_gems(self):
        pool = _Pool()
        pool.connection.balances["gems"] = 5
        with self.assertRaises(InsufficientFundsError):
            asyncio.run(purchase_starr_drop(pool, 1))
        self.assertEqual(pool.connection.balances["gems"], 5)
        self.assertEqual(pool.connection.logs, [])
