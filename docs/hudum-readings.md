# Чтение худум бичик

- **Латиница.** Читаем буквенную запись худума с учётом гармонии гласных
  для q/k и γ/g. Сохраняем различия гласных, заданные в Unicode. Селекторы
  начертания в выводе опускаются, поэтому обратное восстановление исходного
  Unicode по латинице может потерять знаки начертания.
  [Сравнение систем](https://transliteration.eki.ee/pdf/Mongolian.pdf).
- **Халхасская кириллица.** Прямой словарь слов и коротких сочетаний.
  Варианты сверяются после снятия селекторов и разделителя гласных.
  Если совпали несколько форм, сначала идёт форма, представленная в
  обоих источниках, затем более короткая форма. Бот показывает число
  неоднозначных слов. Незнакомые фрагменты остаются в худуме.
  [Словари Eck и Mazaalai, CC0](https://github.com/suragch/mongolian-datasets/tree/bccea69accbcba06e503cb55d8176f55c56a3d68).
- **Калмыцкое переложение.** Встроенный худум → тодо преобразует запись,
  затем существующая модель читает тодо по-калмыцки. Результат
  приблизительный и может сохранять конструкции исходного языка.
- **Монгольская кириллица → худум.** Gege работает локально. Слово
  остаётся на кириллице, если движок нашёл только угадывание по буквам.
  В готовом файле собраны правила Gege под MIT и пары Eck и Mazaalai
  под CC0. Два словарных набора Gege с отдельными условиями в сборку
  не входят.
  [Gege converter](https://github.com/gege-mn/gege-converter).

## Сборка словаря

Скачать исходный репозиторий `suragch/mongolian-datasets` на коммите
`bccea69accbcba06e503cb55d8176f55c56a3d68` и выполнить из корня Тодрхи:

```bash
python -m tools.build_hudum_khalkha /путь/к/mongolian-datasets model/hudum_khalkha.tsv.gz
```

Первая колонка — ключ на худуме, остальные — варианты на кириллице.
Используются только Unicode-колонки источников.

## Пересборка конвертера монгольской кириллицы

Для работы используется готовый `tools/khalkha/convert.bundle.mjs`.
Пакеты npm нужны только при пересборке этого файла.

Манифесты для пересборки хранятся отдельно от запуска бота.
Скопируйте их во временный каталог под именами npm:

```bash
khalkha_build_dir=$(mktemp -d)
cp tools/khalkha/package.build.json "$khalkha_build_dir/package.json"
cp tools/khalkha/package-lock.build.json "$khalkha_build_dir/package-lock.json"
cp tools/khalkha/build.mjs tools/khalkha/convert-source.mjs "$khalkha_build_dir/"
npm ci --prefix "$khalkha_build_dir" --ignore-scripts
python -m tools.build_hudum_khalkha /путь/к/mongolian-datasets model/hudum_khalkha.tsv.gz \
  --forward-json "$khalkha_build_dir/forward.json"
node "$khalkha_build_dir/build.mjs" "$khalkha_build_dir/forward.json" tools/khalkha/convert.bundle.mjs
```

[Лицензия MIT](../tools/khalkha/LICENSE.gege) применяется к коду и правилам
Gege. Данные в сборке происходят из указанных выше словарей CC0.
