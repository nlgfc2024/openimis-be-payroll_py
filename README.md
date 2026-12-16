# openIMIS Backend payroll reference module

## Payroll and Benefit Management Models and Their Fields

### PayrollStatus
- Represents the status of a payroll.
- Available statuses:
  - PENDING_APPROVAL
  - APPROVE_FOR_PAYMENT
  - REJECTED
  - RECONCILED

### BenefitConsumptionStatus
- Represents the status of benefit consumption.
- Available statuses:
  - ACCEPTED
  - CREATED
  - APPROVE_FOR_PAYMENT
  - REJECTED
  - DUPLICATE
  - RECONCILED

### PaymentPoint
- **name**: Name of the payment point.
- **location**: Foreign key to `Location`.
- **ppm**: Foreign key to `User`.

### Payroll
- **name**: Name of the payroll.
- **payment_plan**: Foreign key to `PaymentPlan`.
- **payment_cycle**: Foreign key to `PaymentCycle`. Required when creating a payroll; the cycle must
  fall within the payment plan's validity (`date_valid_from`/`date_valid_to`, open-ended when there is
  no end date), otherwise creation is rejected.
- **payment_point**: Foreign key to `PaymentPoint`.
- **status**: Status of the payroll (uses `PayrollStatus` choices).
- **payment_method**: Method of payment.
- **date_valid_from** / **date_valid_to**: Default to the payment cycle's start and end dates when the
  payroll is created. Dates sent by the client are kept if they fall within the cycle (the start not
  before the cycle's start, the end not after the cycle's end, and the end not before the start);
  otherwise creation is rejected. A consolidated payroll takes its cycle's dates.
- **json_ext.left_out**: The beneficiaries the payment plan's calculation did not pay, and why, as
  `{"count": n, "items": [...]}`. A calculation reports them by returning `{"left_out": [...]}`; the
  timesheet rule does, with the person or household, project and reason of each enrollment. The payroll
  keeps the count and the first 1000 items (payroll lists read `json_ext`). Absent when nobody was left
  out. Only the calculation sets it: a `left_out` sent when a payroll is created is dropped, so a payroll
  created from failed invoices doesn't keep its source's list.

### PayrollBill
- **payroll**: Foreign key to `Payroll`.
- **bill**: Foreign key to `Bill`.

### PaymentAdaptorHistory
- **payroll**: Foreign key to `Payroll`.
- **total_amount**: Total amount as a string.
- **bills_ids**: JSON field for bill IDs.

### BenefitConsumption
- **individual**: Foreign key to `Individual`.
- **photo**: Text field for photo.
- **code**: Code for benefit consumption.
- **date_due**: Due date.
- **receipt**: Receipt number.
- **amount**: Amount (decimal).
- **type**: Type of benefit.
- **status**: Status of benefit consumption (uses `BenefitConsumptionStatus` choices).

### BenefitAttachment
- **benefit**: Foreign key to `BenefitConsumption`.
- **bill**: Foreign key to `Bill`.

### PayrollBenefitConsumption
- **payroll**: Foreign key to `Payroll`.
- **benefit**: Foreign key to `BenefitConsumption`.

### CsvReconciliationUpload
- **payroll**: Foreign key to `Payroll`.
- **status**: Status of the reconciliation upload (uses `CsvReconciliationUpload.Status` choices).
- **error**: JSON field for errors.
- **file_name**: Name of the file.

### PayrollMutation
- **payroll**: Foreign key to `Payroll`.
- **mutation**: Foreign key to `MutationLog`.

## Payroll approval and Benefit Plan access

Payroll approval tasks require a task-management version that supports
`trusted_internal` and task Benefit Plan ownership, including migration
`0011_task_benefit_plan_ownership`, and the corresponding shared
social-protection authorization helpers. Deploy these modules together.
When Benefit Plan access control is enabled, generated benefits are linked to
their authorized payroll before their bill attachments are created.

## Digital Means of Payment Configuration

This section details the configuration settings required for integrating with a digital payment gateway. The settings are defined in the application's configuration file (`apps.py`).

## Reconciliation Upload Validation Configuration

- **csv_reconciliation_blocking_mismatch_reasons**: Mismatch reasons that prevent a row from being applied. Any blocking row rejects the whole upload; no rows are applied.
- **National ID mismatch**: Blocks consolidated payroll uploads and is treated as a warning for standard payroll uploads.
- **csv_reconciliation_warning_mismatch_reasons**: Safe data mismatches configured to remain valid. Structural and payment-integrity failures cannot be configured as warnings.
- **csv_reconciliation_amount_tolerance**: Maximum permitted absolute difference between the submitted and expected amount. The default is `0`.
- **csv_reconciliation_micro_catchment_column**: CSV header containing the micro-catchment value. The default is `Micro Catchment`.
- **enable_maker_checker_for_reconciliation_upload**: Controls the reconciliation approval workflow. The default is `true`, which creates a `payroll_reconciliation` task for a second user to approve. Set it to `false` only where a valid upload should be applied immediately. Changing this setting does not alter existing waiting uploads or their tasks; a later valid upload supersedes the waiting upload and fails its open task as usual.

Payroll downloads use a fixed 21-column field set and order for standard and
consolidated payrolls. The displayed column headings come from the
reconciliation module configuration, so an exported CSV can always be uploaded
back to the same instance. `Source Payroll` is blank for standard payrolls and
contains the originating payroll name for consolidated rows. Reviewed CSV
downloads add `Validation Status` and `Mismatch Reasons` per row; variable
extra-info is not included. The `Receipt` field is not part of the export
schema and can be added to an upload when a payment reference is required.

```text
Source Payroll, Payroll Name, Payroll Status, District Name, Micro Catchment,
Form Number, Phone Number, First Name, Last Name, National ID, Gender,
Account Number, Account Name, Bank, Code, Status, Amount,
Withdrawal fee (<currency>), Amount to pay (gross + fee) (<currency>), Type, Paid
```

`<currency>` is the configured core currency (MWK in Malawi deployments).

### Configuration Parameters

- **gateway_base_url**: The base URL of the payment gateway's API.
  - Example: `"http://41.175.18.170:8070/api/mobile/v1/"`

- **endpoint_payment**: The endpoint for processing payments.
  - Example: `"mock/payment"`

- **endpoint_reconciliation**: The endpoint for reconciling payments.
  - Example: `"mock/reconciliation"`

- **payment_gateway_api_key**: The API key for authenticating with the payment gateway. It is retrieved from environment variables.

- **payment_gateway_basic_auth_username**: The username for basic authentication with the payment gateway. It is retrieved from environment variables.

- **payment_gateway_basic_auth_password**: The password for basic authentication with the payment gateway. It is retrieved from environment variables.

- **payment_gateway_timeout**: The timeout setting for requests to the payment gateway, in seconds.
  - Example: `5`

- **payment_gateway_auth_type**: The type of authentication used by the payment gateway. It can be either 'token' or 'basic'.
  - Example: `"basic"`

- **payment_gateway_class**: The class that handles interactions with the payment gateway.
  - Example: `"payroll.payment_gateway.MockedPaymentGatewayConnector"`

- **receipt_length**: The length of the receipt generated for transactions.
  - Example: `8`

### Example Configuration

```python
{
    "gateway_base_url": "http://41.175.18.170:8070/api/mobile/v1/",
    "endpoint_payment": "mock/payment",
    "endpoint_reconciliation": "mock/reconciliation",
    "enable_maker_checker_for_reconciliation_upload": True,
    "payment_gateway_api_key": os.getenv('PAYMENT_GATEWAY_API_KEY'),
    "payment_gateway_basic_auth_username": os.getenv('PAYMENT_GATEWAY_BASIC_AUTH_USERNAME'),
    "payment_gateway_basic_auth_password": os.getenv('PAYMENT_GATEWAY_BASIC_AUTH_PASSWORD'),
    "payment_gateway_timeout": 5,
    "payment_gateway_auth_type": "basic",
    "payment_gateway_class": "payroll.payment_gateway.MockedPaymentGatewayConnector",
    "receipt_length": 8
}
```

### Integrating the Payment Gateway

To integrate the payment gateway, you need to define a class that extends the `PaymentGatewayConnector` and implements the necessary methods to handle payment and reconciliation requests.

### Example Implementation of Payment Gateway Integration

```python
from payroll.payment_gateway.payment_gateway_connector import PaymentGatewayConnector

class MockedPaymentGatewayConnector(PaymentGatewayConnector):
    def send_payment(self, invoice_id, amount, **kwargs):
        payload = {"invoiceId": str(invoice_id), "amount": str(amount)}
        response = self.send_request(self.config.endpoint_payment, payload)
        if response:
            response_text = response.text
            expected_message = f"{invoice_id} invoice of {amount} accepted to be paid"
            if response_text == expected_message:
                return True
        return False

    def reconcile(self, invoice_id, amount, **kwargs):
        payload = {"invoiceId": str(invoice_id), "amount": str(amount)}
        response = self.send_request(self.config.endpoint_reconciliation, payload)
        if response:
            return response.text == "true"
        return False
```

## Environment Variables

Make sure to set the following environment variables in your environment:

- `PAYMENT_GATEWAY_API_KEY`: Your API key for the payment gateway.
- `PAYMENT_GATEWAY_BASIC_AUTH_USERNAME`: Your username for basic authentication.
- `PAYMENT_GATEWAY_BASIC_AUTH_PASSWORD`: Your password for basic authentication.

You can use either basic authentication or token authentication. Set the following variable accordingly:

## Payment Point-Specific Payment Gateway Configuration

The system supports configuring different payment gateway settings for specific payment points. This feature allows organizations to work with multiple payment providers.

### Configuration Structure

Payment point-specific configurations are defined in the Django settings file under the `PAYMENT_GATEWAYS` dictionary. Each payment point has its own configuration dictionary that can override any of the global payment gateway settings:

```python
PAYMENT_GATEWAYS = {
    'payment_point_name_1': {
        'gateway_base_url': 'https://api.payment-provider1.com/v1/',
        'endpoint_payment': 'payments',
        'endpoint_reconciliation': 'reconciliation',
        'payment_gateway_auth_type': 'token',
        'payment_gateway_api_key': 'payment_point_1_api_key',
        'payment_gateway_timeout': 10,
        'payment_gateway_class': 'payroll.payment_gateway.CustomPaymentGatewayConnector'
    },
    'payment_point_name_2': {
        'gateway_base_url': 'https://api.payment-provider2.com/v2/',
        'endpoint_payment': 'process-payment',
        'endpoint_reconciliation': 'verify-payment',
        'payment_gateway_auth_type': 'basic',
        'payment_gateway_basic_auth_username': 'payment_point_2_username',
        'payment_gateway_basic_auth_password': 'payment_point_2_password',
        'payment_gateway_timeout': 15,
        'payment_gateway_class': 'payroll.payment_gateway.AlternatePaymentGatewayConnector'
    }
}
```

### Configuration Parameters

Each payment point configuration can include the following parameters:

- **gateway_base_url**: The base URL for the payment gateway API specific to this payment point.
- **endpoint_payment**: The endpoint for processing payments.
- **endpoint_reconciliation**: The endpoint for reconciling payments.
- **payment_gateway_auth_type**: The authentication method ('token' or 'basic').
- **payment_gateway_api_key**: The API key for token authentication.
- **payment_gateway_basic_auth_username**: The username for basic authentication.
- **payment_gateway_basic_auth_password**: The password for basic authentication.
- **payment_gateway_timeout**: The timeout in seconds for API requests.
- **payment_gateway_class**: The Python class that implements the payment gateway connector.

### Default Fallback

If a parameter is not specified in the payment point configuration, the system will use the global value defined in `PayrollConfig`.

### How Payment Point Configuration is Applied

When processing a payroll, the system uses the `payment_point` name on the `Payroll` model to determine which configuration to use:

1. If the `payment_point` value matches a key in the `PAYMENT_GATEWAYS` dictionary, the system uses that configuration.
2. If no matching configuration is found, or if `payment_point` is not set, the system uses the global configuration.

### Custom Payment Gateway Connector Classes

The `payment_gateway_class` parameter allows each payment point to use a different implementation for interacting with the payment gateway. This is particularly useful when different payment points need to integrate with completely different payment providers.

To create a custom connector:

1. Create a class that extends `PaymentGatewayConnector`
2. Implement the `send_payment` and `reconcile` methods
3. Specify the fully-qualified class name in the payment point configuration

Example connector implementation:

```python
from payroll.payment_gateway.payment_gateway_connector import PaymentGatewayConnector

class CustomPaymentGatewayConnector(PaymentGatewayConnector):
    def send_payment(self, invoice_id, amount, **kwargs):
        payload = {
            "reference": str(invoice_id),
            "amount": float(amount),
            "currency": "USD"
        }
        response = self.send_request(self.config.endpoint_payment, payload)
        if response and response.status_code == 200:
            data = response.json()
            return data.get('status') == 'success'
        return False

    def reconcile(self, invoice_id, amount, **kwargs):
        payload = {
            "reference": str(invoice_id),
            "amount": float(amount)
        }
        response = self.send_request(self.config.endpoint_reconciliation, payload)
        if response and response.status_code == 200:
            data = response.json()
            return {
                "transaction_id": data.get('transaction_id'),
                "status": data.get('status'),
                "timestamp": data.get('timestamp')
            }
        return False
```

### Security Considerations

Payment gateway credentials should be stored securely:

1. Do not hardcode API keys or passwords in your settings file
2. Use environment variables to store sensitive information
3. Consider using a secrets management solution for production environments

Example secure configuration:

```python
PAYMENT_GATEWAYS = {
    'secure_payment_point': {
        'gateway_base_url': os.getenv('PAYMENT_POINT_URL'),
        'payment_gateway_auth_type': 'token',
        'payment_gateway_api_key': os.getenv('PAYMENT_POINT_API_KEY')
    }
}
```

## Payment Flow for Online Payroll Payments

When the `payment_method` of a Payroll is set to `StrategyOnlinePayment`, the configuration described below is required for the payment and reconciliation process.

### Instructions for Making a Payment

1. **Populate/Generate Payroll**: Ensure the payroll has `payment_method='StrategyOnlinePayment'`.
2. **Accept or Reject Payroll**: Use the maker-checker logic to either accept or reject the payroll.
3. **Accepted Payroll**:
   - Navigate to `Legal and Finance (Payments) -> Accepted Payrolls`.
   - Click the `Make Payment` button. This triggers the payment flow defined in the configuration.
4. **Invoice Submission**:
   - If all invoices are sent successfully, go to the view reconciliation summary.
   - Invoices that were accepted will have their status changed from `Accepted` to `Approved for Payment`.
5. **Close Payroll**:
   - In the same view, click the `Accept and Close Payroll` button.
6. **Task View**:
   - Go to payroll details and click the `Tasks` view.
   - At the top of the searcher, you should see a `Reconciliation` task.
7. **Accept or Reject Task**:
   - Accept or reject the reconciliation task.
   - If accepted, the reconciliation flow is triggered. Payments are reconciled if the feedback from the payment gateway is successful without any issues. The status for the benefit will be `Reconciled`. The payroll will now be visible in `Payrolls -> Reconciled Payrolls`.
8. **Error Handling**:
   - Even if the payroll is reconciled, some benefits might not be paid due to errors.
   - The status will remain `Approved for Payment`.
   - Errors can be viewed by clicking the `Error` button.
   - Unpaid Payroll's invoices can be recreated during re-creation of payroll in reconciled payroll
9. **Recreate Unpaid Invoices**:
   - Unpaid payroll invoices can be recreated during the re-creation of payroll in the reconciled payroll section.
   - The unpaid invoices will be included in the new payroll.
   - Use the `Create Payroll from Unpaid Invoices` button available when you go to `Legal and Finance -> Reconciled Payrolls -> View Reconciled Payroll -> Create Payment from Failed Invoice`.

## Payment Flow for Offline Payroll Payments

When the `payment_method` of a Payroll is set to `StrategyOfflinePayment`, the configuration described below is required for the offline payment and reconciliation process.

### Instructions for Making an Offline Payment

1. **Create Payroll**:
   - Navigate to `Legal and Finance (Payments) -> Payrolls`.
   - Click the `+` (add payroll) button to create a new payroll.
2. **Choose Payment Method**:
   - Select `StrategyOfflinePayment` as the payment method.
3. **Accept or Reject Payroll**:
   - Use the maker-checker logic to either accept or reject the payroll.
   - Go to the `Tasks` tab on the payroll details page to perform this action.
4. **Accepted Payroll**:
   - If the payroll task is accepted, a new button `Upload Payment Data` becomes available.
   - Click `Download` to view the `invoices` attached to the payroll in CSV format.
5. **Prepare Reconciliation File**:
   - To reconcile a benefit/invoice, fill in the `Paid` column with `Yes` and generate a `Receipt` number.
   - If the payment is not made, do not add a receipt number and set the `Paid` column to `No`. Alternatively, remove the unpaid record from the file entirely.
6. **Upload Payment Data**:
   - Once the file is prepared, upload it by clicking `Upload Payment Data`.
   - After uploading, you should see the `payments` data reconciled based on the `Paid` status and the presence of a receipt number.
7. **Reconcile Payroll**:
   - Click `View Reconciliation Summary` under `Legal and Finance (Payments) -> Reconciled Payrolls`.
   - If you click `Approve and Close`, to confirm the reconciliation, go to `Tasks` either in the `All Tasks` view or on the `Payroll` page in the `Tasks` tab.
8. **Recreate Unpaid Invoices**:
   - Unpaid payroll invoices can be recreated during the re-creation of payroll in the reconciled payroll section.
   - The unpaid invoices will be included in the new payroll.
   - Use the `Create Payroll from Unpaid Invoices` button available when you go to `Legal and Finance -> Reconciled Payrolls -> View Reconciled Payroll -> Create Payment from Failed Invoice`.

## Consolidated Payroll - Deferred Scope

The following features are intentionally deferred and planned for follow-up work:

1. **Two-stage approval workflow**: District-level approval (DPD/Director) followed by national-level approval (EPS/National) with reject-back capability.
2. **Payment gateway integration**: Fee bands use the provider saved with the beneficiary's KYC details; sending bank/account details as payout instructions remains follow-up work.
3. **Consolidated wagesheet summary**: Summary reporting for consolidated payroll transactions.
4. **Linking payments with grievances**: Flagging payment statuses as partially paid, fully paid, or not paid, and linking to grievance workflows.

After a consolidated payroll is reconciled, its source payrolls are marked
reconciled while retaining their source membership and audit context. Any
benefits still awaiting payment remain eligible for the existing unpaid-invoice
recovery flow; already reconciled benefits are not moved into the recovery
payroll.

Withdrawal fees are calculated from the configured provider fee bands and
snapshotted when payrolls are consolidated. The government pays this fee on top
of the wage; it is not deducted from the beneficiary's benefit amount. If a
provider or fee band is unavailable, the affected benefits are flagged for
review and the payroll can still proceed with a zero-fee snapshot.
