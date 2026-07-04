from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='utilisateur',
            name='salaire_journalier',
            field=models.PositiveIntegerField(
                default=0,
                help_text='Salaire journalier en FCFA (base de calcul de la paie mensuelle)',
            ),
        ),
    ]
