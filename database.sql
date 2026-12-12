-- =====================================================================
--  PUR EN LONYO COOPERATIVE MANAGEMENT SYSTEM - DATABASE
--  For XAMPP (MariaDB). Import in phpMyAdmin, or let start.bat do it.
--  Safe to run more than once: nothing is dropped, missing parts are added.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS pur_en_lonyo
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE pur_en_lonyo;

-- ---------------------------------------------------------------------
-- ADMINISTRATORS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS admin_users (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    username        VARCHAR(100) NOT NULL UNIQUE,
    password_hash   VARCHAR(255) NOT NULL,
    full_name       VARCHAR(150) NOT NULL,
    role            VARCHAR(50)  NOT NULL DEFAULT 'Admin',
    is_active       TINYINT(1)   NOT NULL DEFAULT 1,
    last_login      DATETIME     NULL,
    created_at      TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

ALTER TABLE admin_users ADD COLUMN IF NOT EXISTS last_login DATETIME NULL;

-- Default login:  admin  /  Admin@123   (change it under Settings after first login)
INSERT IGNORE INTO admin_users (username, password_hash, full_name, role)
VALUES (
    'admin',
    'scrypt:32768:8:1$IWJM8mcw2tVw0ljc$48df75503c600f3be23f74ac234f0a59cc1db2abbd101f24488131f4001c922dc382bc8f105e61aef8ddf0d4873d9d9f97b307f413b62d418c813ed313be40c6',
    'System Administrator',
    'Admin'
);

-- ---------------------------------------------------------------------
-- MEMBERS
-- normalized_phone is calculated automatically (e.g. +256 772-123456 -> 0772123456)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS members (
    id                    INT AUTO_INCREMENT PRIMARY KEY,
    membership_number     VARCHAR(50)  NOT NULL UNIQUE,
    full_name             VARCHAR(150) NOT NULL,
    gender                VARCHAR(10)  NULL,
    date_of_birth         DATE         NULL,
    national_id           VARCHAR(50)  NULL,
    phone                 VARCHAR(30)  NULL,
    normalized_phone      VARCHAR(30) AS (
        CASE
            WHEN REPLACE(REPLACE(REPLACE(REPLACE(phone,' ',''),'-',''),'(',''),')','') LIKE '+256%'
                THEN CONCAT('0', SUBSTRING(REPLACE(REPLACE(REPLACE(REPLACE(phone,' ',''),'-',''),'(',''),')',''), 5))
            WHEN REPLACE(REPLACE(REPLACE(REPLACE(phone,' ',''),'-',''),'(',''),')','') LIKE '256%'
                THEN CONCAT('0', SUBSTRING(REPLACE(REPLACE(REPLACE(REPLACE(phone,' ',''),'-',''),'(',''),')',''), 4))
            ELSE NULLIF(REPLACE(REPLACE(REPLACE(REPLACE(phone,' ',''),'-',''),'(',''),')',''), '')
        END
    ) STORED,
    email                 VARCHAR(150) NULL,
    address               VARCHAR(255) NULL,
    date_joined           DATE         NOT NULL,
    membership_status     VARCHAR(20)  NOT NULL DEFAULT 'Active',
    membership_fee        DECIMAL(12,2) NOT NULL DEFAULT 0,
    share_capital         DECIMAL(14,2) NOT NULL DEFAULT 0,
    number_of_shares      INT          NOT NULL DEFAULT 0,
    main_crop             VARCHAR(100) NULL,
    farm_location         VARCHAR(255) NULL,
    farm_size             DECIMAL(10,2) NULL,
    estimated_production  DECIMAL(12,2) NULL,
    created_at            TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_members_status (membership_status),
    INDEX idx_members_phone (normalized_phone)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- PRODUCTS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS products (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    product_name  VARCHAR(150) NOT NULL,
    category      VARCHAR(100) NULL,
    description   TEXT         NULL,
    quantity      DECIMAL(12,2) NOT NULL DEFAULT 0,
    unit          VARCHAR(30)  NULL,
    price         DECIMAL(12,2) NOT NULL DEFAULT 0,
    status        VARCHAR(30)  NOT NULL DEFAULT 'Available',
    image         VARCHAR(255) NULL,
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_products_status (status)
) ENGINE=InnoDB;

ALTER TABLE products ADD COLUMN IF NOT EXISTS image VARCHAR(255) NULL;

-- ---------------------------------------------------------------------
-- SUPPLY REQUESTS (from the public Products page)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS supply_requests (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    product_id          INT          NOT NULL,
    customer_name       VARCHAR(150) NOT NULL,
    customer_phone      VARCHAR(30)  NOT NULL,
    customer_email      VARCHAR(150) NULL,
    quantity_requested  DECIMAL(12,2) NULL,
    message             TEXT         NULL,
    request_method      VARCHAR(30)  NOT NULL DEFAULT 'Website',
    status              VARCHAR(30)  NOT NULL DEFAULT 'Pending',
    created_at          TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_supply_status (status),
    CONSTRAINT fk_supply_product FOREIGN KEY (product_id)
        REFERENCES products(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- EVENTS + EVENT PHOTO GALLERY
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS events (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    title        VARCHAR(200) NOT NULL,
    description  TEXT         NULL,
    event_date   DATE         NOT NULL,
    event_time   TIME         NULL,
    location     VARCHAR(200) NULL,
    organizer    VARCHAR(150) NULL,
    cover_image  VARCHAR(255) NULL,
    created_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_events_date (event_date)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS event_images (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    event_id     INT          NOT NULL,
    image_path   VARCHAR(255) NOT NULL,
    caption      VARCHAR(255) NULL,
    uploaded_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_event_images_event FOREIGN KEY (event_id)
        REFERENCES events(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- ADVERTISEMENTS (shown on the public home page)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS advertisements (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    title        VARCHAR(200) NOT NULL,
    product_id   INT          NULL,
    image        VARCHAR(255) NULL,
    description  TEXT         NULL,
    price        DECIMAL(12,2) NOT NULL DEFAULT 0,
    contact      VARCHAR(150) NULL,
    start_date   DATE         NOT NULL,
    end_date     DATE         NOT NULL,
    status       VARCHAR(20)  NOT NULL DEFAULT 'Active',
    created_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_ads_product FOREIGN KEY (product_id)
        REFERENCES products(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- ONLINE MEMBERSHIP APPLICATIONS + HISTORY
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS membership_applications (
    id                    INT AUTO_INCREMENT PRIMARY KEY,
    application_number    VARCHAR(20)  NULL UNIQUE,
    full_name             VARCHAR(150) NOT NULL,
    email                 VARCHAR(150) NULL,
    phone                 VARCHAR(30)  NOT NULL,
    farm_type             VARCHAR(150) NOT NULL,
    shares_requested      INT          NOT NULL DEFAULT 1,
    total_amount          DECIMAL(14,2) NOT NULL DEFAULT 0,
    status                VARCHAR(20)  NOT NULL DEFAULT 'Pending',
    rejection_reason      TEXT         NULL,
    payment_status        VARCHAR(20)  NOT NULL DEFAULT 'Unverified',
    registered_member_id  INT          NULL,
    created_at            TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_app_status (status),
    INDEX idx_app_payment (payment_status),
    CONSTRAINT fk_app_member FOREIGN KEY (registered_member_id)
        REFERENCES members(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS membership_application_history (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    application_id  INT          NOT NULL,
    action_type     VARCHAR(50)  NOT NULL,
    old_value       VARCHAR(150) NULL,
    new_value       VARCHAR(150) NULL,
    remarks         TEXT         NULL,
    changed_by      VARCHAR(100) NULL,
    changed_at      TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_history_app FOREIGN KEY (application_id)
        REFERENCES membership_applications(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- CONTACT MESSAGES (from the public Contact page)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS contact_messages (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    full_name   VARCHAR(150) NOT NULL,
    email       VARCHAR(150) NULL,
    phone       VARCHAR(30)  NULL,
    message     TEXT         NOT NULL,
    is_read     TINYINT(1)   NOT NULL DEFAULT 0,
    created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
