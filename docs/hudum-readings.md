# Чтение худум бичик

- **Латиница.** Читаем буквенную запись худума с учётом гармонии гласных
  для q/k и γ/g. Сохраняем различия гласных, заданные в Unicode. Селекторы
  начертания в выводе опускаются, поэтому обратное восстановление исходного
  Unicode по латинице может потерять знаки начертания.
  [Сравнение систем](https://transliteration.eki.ee/pdf/Mongolian.pdf).
- **Монгольская кириллица → худум.** Gege работает локально. Слово
  остаётся на кириллице, если движок нашёл только угадывание по буквам.
  В готовом файле собраны правила Gege под MIT и пары Eck и Mazaalai
  под CC0. Два словарных набора Gege с отдельными условиями в сборку
  не входят.
  [Gege converter](https://github.com/gege-mn/gege-converter).

## Пересборка конвертера монгольской кириллицы

Для работы используется готовый `tools/khalkha/convert.bundle.mjs`.
Пакеты npm нужны только при пересборке этого файла. Для неё
используется репозиторий [словарей Eck и Mazaalai, CC0](https://github.com/suragch/mongolian-datasets/tree/bccea69accbcba06e503cb55d8176f55c56a3d68).

```bash
npm ci --prefix tools/khalkha --ignore-scripts
python -m tools.build_hudum_khalkha /путь/к/mongolian-datasets /tmp/todorxoi-khalkha-forward.json
node tools/khalkha/build.mjs /tmp/todorxoi-khalkha-forward.json tools/khalkha/convert.bundle.mjs
```

[Лицензия MIT](../tools/khalkha/LICENSE.gege) применяется к коду и правилам
Gege. Данные в сборке происходят из указанных выше словарей CC0.
