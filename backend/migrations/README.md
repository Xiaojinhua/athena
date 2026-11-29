# Database Migrations (Alembic)

本目录用于存放 PostgreSQL + `pgvector` 的 Alembic 数据库迁移脚本。

在 Phase 1 正式编写 ORM 模型后，可通过以下命令初始化与执行迁移：

```bash
alembic init -t async backend/migrations
alembic revision --autogenerate -m "init_core_schema"
alembic upgrade head
```
