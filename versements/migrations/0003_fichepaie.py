import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('versements', '0002_historiqueversement'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='FichePaie',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True,
                                           serialize=False, verbose_name='ID')),
                ('mois', models.PositiveSmallIntegerField(
                    help_text='1=janvier … 12=décembre')),
                ('annee', models.PositiveSmallIntegerField()),
                ('salaire_journalier_snapshot', models.PositiveIntegerField(
                    default=0,
                    help_text='Salaire journalier figé au moment du versement')),
                ('reliquat_reporte', models.IntegerField(
                    default=0,
                    help_text='Reliquat non déduit conservé pour le mois prochain')),
                ('est_verse', models.BooleanField(default=False)),
                ('date_versement', models.DateTimeField(blank=True, null=True)),
                ('cree_le', models.DateTimeField(auto_now_add=True)),
                ('modifie_le', models.DateTimeField(auto_now=True)),
                ('distributeur', models.ForeignKey(
                    limit_choices_to={'role': 'distributeur'},
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='fiches_paie',
                    to=settings.AUTH_USER_MODEL,
                )),
                ('verse_par', models.ForeignKey(
                    blank=True, null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='paies_versees',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={
                'verbose_name': 'Fiche de paie',
                'verbose_name_plural': 'Fiches de paie',
                'ordering': ['-annee', '-mois', 'distributeur__nom'],
                'unique_together': {('distributeur', 'mois', 'annee')},
            },
        ),
    ]
