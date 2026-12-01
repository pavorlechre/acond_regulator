# Oznámení všem uživatelům MaR

MaR (od 0.18.0b38) si jednou za hodinu přečte `oznameni.json` z větve `dev` a každé nové
oznámení jednou ukáže v okně **Topí AI** pod Schématem s podpisem **Správce**.
Funguje bez tokenu a i bez zapnutého Topí AI.

Formát – seznam, nejnovější nahoře:

```json
[
  {"id": "2026-12-05-a", "datum": "2026-12-05", "text": "Krátká zpráva pro všechny.", "plati_do": "2026-12-20T00:00"}
]
```

- `id` musí být jedinečné (podle něj MaR pozná, co už ukázal).
- `plati_do` je nepovinné; po tomto čase se oznámení novým instalacím neukáže.
- Text krátký (2–3 věty), celý se ukáže v podokně Topí AI.
