"""전용의 실행 서비스(expense-ledger-writer). `python -m expense_ledger.writer`로 띄운다.

원장의 쓰기 역할을 가진 단 하나의 프로세스다. 원장 MCP 서버와 코드 묶음은 같지만
프로세스는 따로이고, MCP 서버는 이 패키지를 불러오지 않는다(contracts/approvals/README.md).
"""
