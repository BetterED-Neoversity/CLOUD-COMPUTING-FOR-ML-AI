# Після практичного завдання: що видалити, а що лишити

## Видалити, щойно інстанс став непотрібним

Інстанс уже нічого не робить приблизно через хвилину після появи `_SUCCESS`: кроки 4–6 читають записані логи й події.

1. Інстанс `<префікс>-profile` (у навчальному акаунті `tlc-<нік>-profile`, у власному `tlc-profile`): Terminate. Зупинка (Stop) не підходить: том EBS і далі коштуватиме грошей.
2. Зачекати хвилину і перевірити, що том EBS зник разом з інстансом:

```bash
aws ec2 describe-volumes --filters Name=tag:Name,Values=$NAME_PREFIX-profile --query 'Volumes[].VolumeId'
```

Очікувана відповідь — порожній список `[]`. Одразу після видалення том ще видно в списку: у нашому другому прогоні він зник за 23 секунди після видалення інстансу.

## Лишити для теми 2

- бакет з префіксами `raw/` і `reports/`;
- роль `<префікс>-reader` та її instance profile;
- групу логів `/<префікс>/profile`.

У темі 2 ці ресурси імпортуються в Terraform. Якщо їх видалити, домашнє завдання 1 доведеться починати з повторення цього практичного завдання.

## Якщо ви припиняєте навчання на курсі

Видаліть і решту: об'єкти та всі їхні версії в бакеті, сам бакет, роль з instance profile, групу логів. Бакет з увімкненим версіонуванням не видаляється, доки в ньому є хоч одна версія об'єкта. Команди нижче виконано в прогоні з префіксом `tlc`, як у власному акаунті; `BUCKET` має містити назву вашого бакета, а `NAME_PREFIX` — ваш префікс.

```bash
aws iam remove-role-from-instance-profile --instance-profile-name "$NAME_PREFIX-reader" --role-name "$NAME_PREFIX-reader"
aws iam delete-instance-profile --instance-profile-name "$NAME_PREFIX-reader"
aws iam delete-role-policy --role-name "$NAME_PREFIX-reader" --policy-name "$NAME_PREFIX-reader-access"
aws iam delete-role --role-name "$NAME_PREFIX-reader"
aws logs delete-log-group --log-group-name "/$NAME_PREFIX/profile"
aws s3api list-object-versions --bucket "$BUCKET" --output json \
  --query '{Objects: Versions[].{Key:Key,VersionId:VersionId}}' > /tmp/tlc-versions.json
aws s3api delete-objects --bucket "$BUCKET" --delete file:///tmp/tlc-versions.json --query 'length(Deleted)'
aws s3api list-object-versions --bucket "$BUCKET" --query '[length(Versions || `[]`), length(DeleteMarkers || `[]`)]' --output text
aws s3api delete-bucket --bucket "$BUCKET"
```

Передостання команда має надрукувати `0	0`: якщо друге число більше за нуль, у бакеті лишилися позначки видалення, і їх теж треба прибрати. Метрику агента в CloudWatch видаляти не потрібно і неможливо: вона перестає коштувати грошей, щойно інстанс зник.
