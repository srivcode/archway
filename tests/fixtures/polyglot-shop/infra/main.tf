resource "aws_s3_bucket" "receipts" {
  bucket = "shop-receipts"
}
resource "aws_s3_bucket_server_side_encryption_configuration" "receipts" {
  bucket = aws_s3_bucket.receipts.id
}
resource "aws_db_instance" "orders_db" {
  engine                  = "postgres"
  storage_encrypted       = true
  backup_retention_period = 7
}
