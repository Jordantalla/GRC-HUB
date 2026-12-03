"""
Fabriques d'objets de test (factory_boy).

Une fabrique crée un objet valide avec des valeurs par défaut cohérentes ;
un test ne précise que ce qui compte pour lui :
    MembershipFactory(role=Role.READER)
"""

import factory
from allauth.account.models import EmailAddress

from apps.accounts.models import User
from apps.organizations.models import Membership, Organization, Role

TEST_PASSWORD = "Mot-de-passe-de-test-42!"


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    # Sequence : chaque utilisateur reçoit une adresse unique (user0@..., user1@...).
    email = factory.Sequence(lambda n: f"user{n}@exemple.test")
    full_name = factory.Sequence(lambda n: f"Utilisateur {n}")

    @factory.post_generation
    def password(self, create, extracted, **kwargs):
        self.set_password(extracted or TEST_PASSWORD)
        if create:
            self.save()
            # Adresse e-mail confirmée : nécessaire pour se connecter (vérification obligatoire).
            EmailAddress.objects.create(user=self, email=self.email, primary=True, verified=True)


class OrganizationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Organization

    name = factory.Sequence(lambda n: f"Organisation fictive {n}")
    sector = "Santé"


class MembershipFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Membership

    user = factory.SubFactory(UserFactory)
    organization = factory.SubFactory(OrganizationFactory)
    role = Role.READER
