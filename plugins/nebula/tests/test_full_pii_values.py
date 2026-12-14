import pytest
from nebula.guard import Guard


@pytest.mark.parametrize('text,sentinel', [
    ('email: CANARYPerson@example.invalid', '@example.invalid'),
    ('Contact CANARYPerson@example.invalid for the fixture.', 'CANARYPerson@example.invalid'),
    ('phone: +6281234567890', '+6281234567890'),
    ('Contact number +6281234567890 belongs to the fixture.', '+6281234567890'),
])
def test_complete_pii_values_masked_through_guard(text, sentinel):
    guard = Guard()
    masked = guard.text(text, guard.session('pii-values'))
    assert sentinel not in masked and '<HG:' in masked
    assert guard.sessions['pii-values'].entries


def test_correct_shape_cloud_key_and_jwt_controls():
    # Shape-only synthetic controls, never accepted by any service.
    for value in ['AKIA' + 'Z9' * 8, 'eyJ' + 'Z' * 12 + '.' + 'a' * 12 + '.' + 'b' * 16]:
        assert value not in Guard().output(value, session_id='shape', platform='api')
