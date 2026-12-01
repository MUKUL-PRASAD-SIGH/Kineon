"""Create the control-plane metadata tables."""

from alembic import op
import sqlalchemy as sa

revision = "0001_metadata"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('identities',
    sa.Column('subject', sa.String(length=255), nullable=False),
    sa.Column('role', sa.String(length=24), nullable=False),
    sa.Column('organization', sa.String(length=255), nullable=True),
    sa.PrimaryKeyConstraint('subject')
    )
    op.create_table('audit_events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('actor', sa.String(length=255), nullable=False),
    sa.Column('action', sa.String(length=24), nullable=False),
    sa.Column('resource_id', sa.Uuid(), nullable=True),
    sa.Column('occurred_at', sa.BigInteger(), nullable=False),
    sa.ForeignKeyConstraint(['actor'], ['identities.subject'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('devices',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner', sa.String(length=255), nullable=False),
    sa.Column('credential_digest', sa.String(length=64), nullable=False),
    sa.ForeignKeyConstraint(['owner'], ['identities.subject'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_devices_owner'), 'devices', ['owner'], unique=False)
    op.create_table('guardian_eligibility',
    sa.Column('patient', sa.String(length=255), nullable=False),
    sa.Column('guardian', sa.String(length=255), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['patient'], ['identities.subject'], ),
    sa.PrimaryKeyConstraint('patient', 'guardian')
    )
    op.create_table('appointments',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('hospital_device', sa.Uuid(), nullable=False),
    sa.Column('patient', sa.String(length=255), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.ForeignKeyConstraint(['hospital_device'], ['devices.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('guardian_pairings',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('patient_device', sa.Uuid(), nullable=False),
    sa.Column('patient', sa.String(length=255), nullable=False),
    sa.Column('guardian', sa.String(length=255), nullable=False),
    sa.Column('guardian_device', sa.Uuid(), nullable=True),
    sa.Column('eligibility_revision', sa.Integer(), nullable=False),
    sa.Column('token_digest', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.BigInteger(), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.ForeignKeyConstraint(['guardian_device'], ['devices.id'], ),
    sa.ForeignKeyConstraint(['patient'], ['identities.subject'], ),
    sa.ForeignKeyConstraint(['patient_device'], ['devices.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_digest')
    )
    op.create_table('notification_registrations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('device_id', sa.Uuid(), nullable=False),
    sa.Column('token_digest', sa.String(length=64), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_digest')
    )
    op.create_index(op.f('ix_notification_registrations_device_id'), 'notification_registrations', ['device_id'], unique=False)
    op.create_table('consultations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('mode', sa.String(length=24), nullable=False),
    sa.Column('hospital_device', sa.Uuid(), nullable=False),
    sa.Column('patient', sa.String(length=255), nullable=False),
    sa.Column('patient_device', sa.Uuid(), nullable=True),
    sa.Column('appointment_id', sa.Uuid(), nullable=True),
    sa.Column('token_digest', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.BigInteger(), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.ForeignKeyConstraint(['appointment_id'], ['appointments.id'], ),
    sa.ForeignKeyConstraint(['hospital_device'], ['devices.id'], ),
    sa.ForeignKeyConstraint(['patient_device'], ['devices.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_digest')
    )
    op.create_index(op.f('ix_consultations_appointment_id'), 'consultations', ['appointment_id'], unique=False)
    op.create_table('grants',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('patient_device', sa.Uuid(), nullable=False),
    sa.Column('recipient_device', sa.Uuid(), nullable=False),
    sa.Column('pairing_id', sa.Uuid(), nullable=True),
    sa.Column('consultation_id', sa.Uuid(), nullable=True),
    sa.Column('snapshot_id', sa.Uuid(), nullable=True),
    sa.Column('revoked_at', sa.BigInteger(), nullable=True),
    sa.Column('receipt_at', sa.BigInteger(), nullable=True),
    sa.Column('forwarded_at', sa.BigInteger(), nullable=True),
    sa.Column('last_message', sa.Uuid(), nullable=True),
    sa.CheckConstraint('(pairing_id IS NOT NULL AND consultation_id IS NULL AND snapshot_id IS NULL) OR (pairing_id IS NULL AND consultation_id IS NOT NULL AND snapshot_id IS NOT NULL)', name='grant_source'),
    sa.ForeignKeyConstraint(['consultation_id'], ['consultations.id'], ),
    sa.ForeignKeyConstraint(['pairing_id'], ['guardian_pairings.id'], ),
    sa.ForeignKeyConstraint(['patient_device'], ['devices.id'], ),
    sa.ForeignKeyConstraint(['recipient_device'], ['devices.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('consultation_id'),
    sa.UniqueConstraint('pairing_id')
    )
    op.create_index(op.f('ix_grants_patient_device'), 'grants', ['patient_device'], unique=False)
    op.create_index(op.f('ix_grants_recipient_device'), 'grants', ['recipient_device'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_grants_recipient_device'), table_name='grants')
    op.drop_index(op.f('ix_grants_patient_device'), table_name='grants')
    op.drop_table('grants')
    op.drop_index(op.f('ix_consultations_appointment_id'), table_name='consultations')
    op.drop_table('consultations')
    op.drop_index(op.f('ix_notification_registrations_device_id'), table_name='notification_registrations')
    op.drop_table('notification_registrations')
    op.drop_table('guardian_pairings')
    op.drop_table('appointments')
    op.drop_table('guardian_eligibility')
    op.drop_index(op.f('ix_devices_owner'), table_name='devices')
    op.drop_table('devices')
    op.drop_table('audit_events')
    op.drop_table('identities')
