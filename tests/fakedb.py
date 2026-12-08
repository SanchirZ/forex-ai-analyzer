"""In-memory stand-in for the pymongo calls this project makes, with knobs to make it fail.

Only what accounts.py, push.py, warroom, audit.py and ratelimit.py use is here. Per collection:
    coll.fail = SomeError("...")     every call raises it (MongoDB down)
    coll.fail_ops = {"update_one"}   ... only for these methods (empty: all methods)
    coll.delay = 2.0                 every call sleeps this long first (slow MongoDB)
    coll.dup_next = 1                the next upsert finds the counter created by "another server"
                                     a moment ago: DuplicateKeyError, as pymongo raises it
    coll.calls                       how many calls were made
"""
import copy
import re
import threading
import time


class DuplicateKeyError(Exception):
    code = 11000


class ServerSelectionTimeoutError(Exception):
    """What pymongo raises when no MongoDB server answers."""


_MISSING = object()
_TYPES = {"string": str, "bool": bool, "null": type(None)}


def _match_val(v, cond):
    if isinstance(cond, dict) and cond and all(k.startswith("$") for k in cond):
        for op, arg in cond.items():
            if op == "$regex":
                if v is _MISSING or not isinstance(v, str) or not re.search(arg, v):
                    return False
            elif op == "$in":
                if v is _MISSING or v not in arg:
                    return False
            elif op == "$ne":
                if v is not _MISSING and v == arg:
                    return False
            elif op == "$type":
                if v is _MISSING or not isinstance(v, _TYPES[arg]) or (arg == "string" and isinstance(v, bool)):
                    return False
            elif op == "$exists":
                if (v is not _MISSING) != bool(arg):
                    return False
            elif op in ("$lt", "$lte", "$gt", "$gte"):
                if v is _MISSING or v is None:
                    return False
                if not {"$lt": v < arg, "$lte": v <= arg, "$gt": v > arg, "$gte": v >= arg}[op]:
                    return False
            else:
                raise NotImplementedError(op)
        return True
    return v is not _MISSING and v == cond


def matches(doc, flt):
    for k, cond in (flt or {}).items():
        if k == "$or":
            if not any(matches(doc, f) for f in cond):
                return False
        elif not _match_val(doc.get(k, _MISSING), cond):
            return False
    return True


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction=1):
        if isinstance(key, list):
            key, direction = key[0]
        self.docs.sort(key=lambda d: (d.get(key) is None, d.get(key)), reverse=direction < 0)
        return self

    def limit(self, n):
        self.docs = self.docs[:n]
        return self

    def __iter__(self):
        return iter(copy.deepcopy(self.docs))


class Collection:
    def __init__(self, db, name):
        self.database, self.name = db, name
        self.docs, self.lock, self.unique, self.indexes = {}, threading.RLock(), [], {}
        self.calls, self.fail, self.fail_ops, self.delay, self.dup_next = 0, None, set(), 0.0, 0
        self.write_concerns = []

    def __bool__(self):                                   # as pymongo: no truth tests on collections
        raise NotImplementedError("Collection objects do not implement truth value testing")

    def _op(self, name):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.fail is not None and (not self.fail_ops or name in self.fail_ops):
            raise self.fail

    def with_options(self, write_concern=None, **kw):
        self.write_concerns.append(write_concern)
        return self                                       # same data, same knobs

    def _check_unique(self, doc, skip_id=None):
        for f in self.unique:
            v = doc.get(f)
            if isinstance(v, str) and any(d.get(f) == v and i != skip_id for i, d in self.docs.items()):
                raise DuplicateKeyError(f"E11000 duplicate key {f}")

    def create_index(self, keys, unique=False, name=None, **kw):
        self._op("create_index")
        if name in self.indexes and self.indexes[name] != (keys, unique, kw):
            raise Exception(f"Index already exists with different options: {name}")   # IndexOptionsConflict
        self.indexes[name] = (keys, unique, kw)
        if unique:
            self.unique.append(keys[0][0])
        return name

    def insert_one(self, doc):
        with self.lock:
            self._op("insert_one")
            if doc["_id"] in self.docs:
                raise DuplicateKeyError("E11000 duplicate key _id")
            self._check_unique(doc)
            self.docs[doc["_id"]] = copy.deepcopy(doc)

    def find_one(self, flt=None, projection=None, sort=None):
        with self.lock:
            self._op("find_one")
            hits = [d for d in self.docs.values() if matches(d, flt)]
            if sort:
                hits = list(Cursor(hits).sort(sort[0][0], sort[0][1]).docs)
            return copy.deepcopy(hits[0]) if hits else None

    def find(self, flt=None, projection=None):
        with self.lock:
            self._op("find")
            return Cursor([d for d in self.docs.values() if matches(d, flt)])

    @staticmethod
    def _apply(d, upd):
        for op, kv in upd.items():
            for k, v in kv.items():
                if op == "$set":
                    d[k] = copy.deepcopy(v)
                elif op == "$inc":
                    d[k] = d.get(k, 0) + v
                elif op == "$setOnInsert":
                    pass
                elif op == "$addToSet":
                    d.setdefault(k, [])
                    if v not in d[k]:
                        d[k].append(v)
                elif op == "$push":
                    d.setdefault(k, []).append(v)
                else:
                    raise NotImplementedError(op)

    def _upsert_doc(self, flt, upd):
        new = {k: v for k, v in flt.items() if not k.startswith("$") and not isinstance(v, dict)}
        new.update(copy.deepcopy(upd.get("$setOnInsert", {})))
        self._apply(new, upd)
        return new

    def update_one(self, flt, upd, upsert=False):
        with self.lock:
            self._op("update_one")
            for i, d in self.docs.items():
                if matches(d, flt):
                    new = copy.deepcopy(d)
                    self._apply(new, upd)
                    self._check_unique(new, i)
                    self.docs[i] = new
                    return
            if upsert:
                new = self._upsert_doc(flt, upd)
                self._check_unique(new)
                self.docs[new["_id"]] = new

    def update_many(self, flt, upd):
        with self.lock:
            self._op("update_many")
            for d in self.docs.values():
                if matches(d, flt):
                    self._apply(d, upd)

    def find_one_and_update(self, flt, upd, sort=None, upsert=False, return_document=False, **kw):
        """return_document=True is pymongo's ReturnDocument.AFTER; maxTimeMS etc. are accepted."""
        with self.lock:
            self._op("find_one_and_update")
            hits = [d for d in self.docs.values() if matches(d, flt)]
            if sort:
                hits = list(Cursor(hits).sort(sort[0][0], sort[0][1]).docs)
            if upsert and self.dup_next and "_id" in flt:
                # another server inserted this counter between our lookup and insert
                self.dup_next -= 1
                if flt["_id"] not in self.docs:
                    self.docs[flt["_id"]] = self._upsert_doc(flt, {"$setOnInsert": upd.get("$setOnInsert", {}),
                                                                    "$inc": upd.get("$inc", {})})
                raise DuplicateKeyError("E11000 duplicate key _id")
            if hits:
                before = hits[0]
                after = copy.deepcopy(before)
                self._apply(after, upd)
                self.docs[before["_id"]] = after
                return copy.deepcopy(after if return_document else before)
            if upsert:
                new = self._upsert_doc(flt, upd)
                self.docs[new["_id"]] = new
                return copy.deepcopy(new) if return_document else None
            return None

    def delete_one(self, flt):
        with self.lock:
            self._op("delete_one")
            for i, d in list(self.docs.items()):
                if matches(d, flt):
                    del self.docs[i]
                    return

    def delete_many(self, flt):
        with self.lock:
            self._op("delete_many")
            for i, d in list(self.docs.items()):
                if matches(d, flt):
                    del self.docs[i]

    def count_documents(self, flt):
        with self.lock:
            self._op("count_documents")
            return sum(1 for d in self.docs.values() if matches(d, flt))


class Database:
    def __init__(self):
        self.colls = {}

    def __getitem__(self, name):
        if name not in self.colls:
            self.colls[name] = Collection(self, name)
        return self.colls[name]
